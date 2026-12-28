/**
 * Tests for Settings, the Notebook, ringing reminders and everything that the user can turn or press
 * beside RT, inside the whole window and with a pretend core.
 *
 * jsdom has no modal dialogs, so a small stand-in remembers which one was opened last. Real focus
 * and stacking therefore need a check in a real browser.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Link, Listener } from '../connection'
import type { Approval, ClientMessage, NotebookShown, PcShown, Reminder, RtEvent, SettingsShown } from '../events'

// App.tsx asks for the window's size as soon as it is loaded, which jsdom cannot answer.
vi.hoisted(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
})
vi.mock('../orb/Orb', () => ({ Orb: () => null })) // jsdom cannot draw the animation.
const { App, CONFIRM_WITHIN } = await import('../App')
const { TRUST } = await import('./useHand')
const { GUARD } = await import('./useStill')

const saved: SettingsShown = {
  type: 'settings',
  settings: {
    provider_order: ['claude_code', 'gemini', 'groq', 'xai', 'ollama'],
    claude_code_enabled: false,
    wake_word_enabled: false,
    wake_words: ['RT'],
    voice_replies: true,
    voice: 'ava',
    language: 'auto',
    routines: [{ name: 'Good night', steps: 'Lock the PC' }],
    pictures_enabled: false,
    only_ask_if_dangerous: false,
    start_with_windows: false,
    colours: 'gulal',
  },
  ready: { claude_code: true, gemini: false, groq: false, xai: false, ollama: false, sarvam: false },
  recorded_words: [],
  voice: true,
  first_run: false,
}
const rang: Reminder = { id: 'r', text: 'મમ્મીને ફોન કરવાનો છે', at: '2026-12-26T15:00:00', repeat: 'never', rang: true }
const daily: Reminder = { id: 'd', text: 'Take the tablets', at: '2026-12-27T08:00:00', repeat: 'daily', rang: false }
const book: NotebookShown = {
  type: 'notebook',
  notes: [
    { id: 'n1', text: 'I park on level 3' },
    { id: 'n2', text: 'गाड़ी नीली है' },
  ],
  reminders: [daily],
}
const pc: PcShown = { type: 'pc', volume: 60, muted: false, brightness: 50, battery: 80, charging: false }
const question: Approval = { type: 'approval', id: 'q', tool: 'delete_file', args: {}, reason: 'risky', dangerous: true, by_click: false, whole_task: false, expires_in: 30 }

let root: Root
let core: Listener
let sent: ClientMessage[] = []
let stack: HTMLDialogElement[] = [] // Open dialogs, the topmost one last.
/** Connect the window to this test instead of a real core. */
const start = (listener: Listener): Link => {
  core = listener
  return { send: (message) => sent.push(message) > 0, retry() {}, close() {} }
}

/** Send events from the pretend core. */
const tell = (...events: RtEvent[]) => act(() => events.forEach((event) => core.onEvent(event)))
/** Everything of one type that the window sent. */
const all = <T extends ClientMessage['type']>(type: T) =>
  sent.filter((message): message is Extract<ClientMessage, { type: T }> => message.type === type)
/** The settings in the newest save. */
const lastSave = () => all('save_settings').at(-1)?.settings

/** Find a control by its visible words or its label. */
function control<T extends HTMLElement = HTMLButtonElement>(name: string): T {
  const label = [...document.querySelectorAll('label')].find((each) => each.textContent!.includes(name))
  const button = [...document.querySelectorAll('button')].find((b) => (b.ariaLabel ?? b.textContent) === name)
  return (label?.control ?? button) as unknown as T
}
const click = (name: string) => act(() => control(name).click())
/** Click like a user does, at the current fake time. */
function press(button: HTMLElement): void {
  const event = new MouseEvent('click', { bubbles: true })
  Object.defineProperty(event, 'timeStamp', { value: performance.now() })
  act(() => void button.dispatchEvent(event))
}
/** Let time pass, including screen updates and timers. */
const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms))
/** The button with these words that belongs to this text. */
function buttonOf(words: string, text: string): HTMLElement {
  const about = [...document.querySelectorAll('p')].find((p) => p.textContent === text)!.id
  return [...document.querySelectorAll('button')].find(
    (each) => each.textContent === words && each.getAttribute('aria-describedby')?.split(' ').includes(about),
  )!
}
/** Everything the screen reader was told. */
const told = () => [...document.querySelectorAll('[role=log] p')].map((each) => each.textContent)
const escape = () =>
  act(() => void document.querySelector('dialog')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
const screen = () => document.querySelector('#screen-title')?.textContent

/** Type into a field like a user, so React notices. */
function type(name: string, text: string): void {
  const field = control<HTMLInputElement | HTMLTextAreaElement>(name)
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value')!.set!.call(field, text)
  act(() => void field.dispatchEvent(new Event('input', { bubbles: true })))
}

/** Start the window with these settings, and open the screen if it did not open by itself. */
function open(changes: Partial<SettingsShown> = {}): void {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  tell({ ...saved, ...changes })
  if (!screen()) click('Settings')
}

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.useFakeTimers()
  sent = []
  stack = []
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
    stack.push(this)
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
    stack = stack.filter((each) => each !== this)
  }
  Element.prototype.scrollIntoView = () => {}
  const place = document.createElement('div')
  document.body.replaceChildren(place)
  root = createRoot(place)
})
afterEach(() => {
  act(() => root.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('a second quick change keeps the first one, also while older answers arrive', () => {
  open()
  click('Spoken replies')
  click('ગુજરાતી')
  expect(lastSave()).toEqual({ ...saved.settings, voice_replies: false, language: 'gu' })
  // The answer to the first change arrives late and does not know the second one yet.
  tell({ ...saved, settings: { ...saved.settings, voice_replies: false } })
  expect(control<HTMLInputElement>('ગુજરાતી').checked).toBe(true)
  click('Move Gemini up')
  expect(lastSave()).toMatchObject({ voice_replies: false, language: 'gu', provider_order: ['gemini', 'claude_code', 'groq', 'xai', 'ollama'] })
})

test('a changed voice is saved, and all other settings stay the same', () => {
  const others = { ...saved.settings, wake_words: ['RT', 'Jarvis'], language: 'hi' as const, claude_code_enabled: true }
  open({ settings: others })
  expect(control<HTMLInputElement>('Ava').checked).toBe(true)
  click('Madhur')
  expect(all('save_settings')).toEqual([{ type: 'save_settings', settings: { ...others, voice: 'madhur' } }])
  expect(control<HTMLInputElement>('Madhur').checked).toBe(true)
  expect(control<HTMLInputElement>('हिन्दी').checked).toBe(true) // The two groups do not affect each other.
})

test('without spoken replies the voice cannot be changed, and the screen says why', () => {
  open()
  const about = () => document.querySelector('#speaker-about')!.textContent
  expect(about()).toContain('Press play to hear one.')
  click('Spoken replies')
  expect(about()).toBe('Turn on spoken replies to choose a voice.')
  click('Brian')
  click('Hear Brian')
  expect(lastSave()).toEqual({ ...saved.settings, voice_replies: false }) // Still the save of the switch.
  expect(all('try_voice')).toEqual([])
  expect(control<HTMLInputElement>('Ava').checked).toBe(true) // The earlier choice is kept.
  click('Spoken replies')
  click('Brian')
  expect(lastSave()).toEqual({ ...saved.settings, voice: 'brian' })
})

test('the voices of Sarvam need a key, and its field forgets the key at once', () => {
  open()
  const priya = () => control<HTMLInputElement>('Priya')
  expect(priya().matches(':disabled')).toBe(true)
  type('Sarvam key', 'sk_test-0123')
  click('Save Sarvam key')
  expect(all('save_key')).toEqual([{ type: 'save_key', provider: 'sarvam', key: 'sk_test-0123' }])
  expect(control<HTMLInputElement>('Sarvam key').value).toBe('')
  tell({ ...saved, ready: { ...saved.ready, sarvam: true } })
  expect(document.body.textContent).toContain('Key saved.')
  expect(priya().matches(':disabled')).toBe(false)
  act(() => priya().click())
  expect(lastSave()).toEqual({ ...saved.settings, voice: 'priya' })
})

test('each voice can be heard and stopped, without choosing it', () => {
  open()
  click('Hear Emma')
  expect(all('try_voice')).toEqual([{ type: 'try_voice', voice: 'emma' }])
  expect(control('Stop Emma')).toBeUndefined() // Not before RT really speaks.
  tell({ type: 'state', state: 'speaking' })
  expect(control('Hear Ava')).toBeDefined() // Only the one that plays can be stopped.
  click('Stop Emma')
  expect(all('stop')).toHaveLength(1)
  expect(all('save_settings')).toEqual([])
  tell({ type: 'state', state: 'idle' })
  expect(control('Hear Emma')).toBeDefined()
})

test('a change the core did not keep is taken back on the screen', () => {
  open()
  click('Spoken replies')
  tell({ type: 'error', text: 'The disk is full.' })
  expect(document.querySelector('dialog')!.textContent).toContain('The disk is full.')
  act(() => void vi.advanceTimersByTime(CONFIRM_WITHIN))
  expect(control<HTMLInputElement>('Spoken replies').checked).toBe(true)
})

test('a key is sent once and then exists nowhere in the window', () => {
  const logs = (['log', 'info', 'warn', 'error'] as const).map((name) => vi.spyOn(console, name))
  open()
  const key = 'gsk_test-0123456789'
  type('Groq key', `  ${key} `)
  click('Save Groq key')
  expect(all('save_key')).toEqual([{ type: 'save_key', provider: 'groq', key }])
  /** Everything a key could leak into: the page, its fields, storage and the console. */
  const traces = () =>
    [document.documentElement.outerHTML, ...[...document.querySelectorAll('input')].map((field) => field.value)].join() +
    JSON.stringify([localStorage, sessionStorage, logs.map((log) => log.mock.calls)])
  expect(traces()).not.toContain(key)
  tell({ ...saved }) // Sent for another reason, so it does not answer the question.
  expect(document.body.textContent).toContain('Saving…')
  tell({ ...saved, ready: { ...saved.ready, groq: true } })
  expect(document.body.textContent).toContain('Key saved.')
  expect(traces()).not.toContain(key)

  click('Remove Groq key')
  expect(all('save_key').at(-1)).toEqual({ type: 'save_key', provider: 'groq', key: '' })
  expect(document.body.textContent).toContain('Removing…')
  tell({ ...saved })
  expect(document.body.textContent).toContain('Key removed.')
})

test('a key with a space is not sent, and a failed save is not called saved', () => {
  open()
  type('Gemini key', 'this is not a key')
  click('Save Gemini key')
  expect(all('save_key')).toEqual([])
  type('Gemini key', 'AIza-test')
  click('Save Gemini key')
  expect(document.body.textContent).toContain('Saving…')
  tell({ type: 'error', text: 'RT could not do that (OSError).' })
  tell(saved)
  expect(document.body.textContent).not.toMatch(/Saving…|Removing…|Key saved|Key removed/)
})

test('a question during Settings is on top and answerable, and Settings still works afterwards', () => {
  open()
  tell(question)
  expect(stack.map((dialog) => dialog.getAttribute('aria-labelledby'))).toEqual(['screen-title', 'ask-title'])
  expect(document.activeElement!.textContent).toBe('No')
  act(() => void vi.advanceTimersByTime(1000)) // The question ignores clicks for half a second.
  const yes = new MouseEvent('click', { bubbles: true })
  Object.defineProperty(yes, 'timeStamp', { value: performance.now() })
  act(() => void control('Yes, do it').dispatchEvent(yes))
  expect(all('answer')).toEqual([{ type: 'answer', id: 'q', approved: true }])
  expect(stack).toHaveLength(1)
  click('Use Claude Code')
  expect(lastSave()?.claude_code_enabled).toBe(true)
})

test('a question is also on top if Settings opens by itself during it', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  tell(question)
  tell({ ...saved, first_run: true })
  expect(stack.map((dialog) => dialog.getAttribute('aria-labelledby'))).toEqual(['screen-title', 'ask-title'])
  expect(document.activeElement!.textContent).toBe('No')
})

test('a new user is welcomed once, and closing the welcome saves the settings', () => {
  open({ first_run: true })
  expect(screen()).toBe('Welcome to RT')
  expect(all('open_settings')).toHaveLength(1)
  click('Start using RT')
  expect(all('save_settings')).toEqual([{ type: 'save_settings', settings: saved.settings }])
  expect(screen()).toBeUndefined()
  tell({ ...saved, first_run: true }) // For example the answer to open_settings, arriving late.
  expect(screen()).toBeUndefined()
  click('Settings')
  expect(screen()).toBe('Settings')
})

test('the last wake word stays while the wake word is on, typed or recorded', () => {
  open({ settings: { ...saved.settings, wake_word_enabled: true }, recorded_words: ['દોસ્ત'] })
  click('Remove દોસ્ત')
  expect(all('delete_word')).toEqual([{ type: 'delete_word', name: 'દોસ્ત' }])
  // The core has not answered yet, but this is already the last word.
  click('Remove RT')
  expect(all('save_settings')).toEqual([])
  type('New wake word', ' Dost ')
  click('Add')
  expect(lastSave()?.wake_words).toEqual(['RT', 'Dost'])
  expect(control<HTMLInputElement>('New wake word').value).toBe('')
  click('Remove RT')
  expect(lastSave()?.wake_words).toEqual(['Dost'])
})

test('the wake word cannot be turned on without any word', () => {
  open({ settings: { ...saved.settings, wake_words: [] } })
  expect(control<HTMLInputElement>('Wake word').disabled).toBe(true)
})

test('Escape cancels a recording first, and then closes Settings', () => {
  open()
  type('Name of the word to record', 'દોસ્ત')
  click('Record')
  expect(all('record_word')).toEqual([{ type: 'record_word', name: 'દોસ્ત' }])
  tell({ type: 'recording', name: 'દોસ્ત', status: 'speak', step: 2, steps: 3, text: '' })
  expect(document.body.textContent).toContain('Say “દોસ્ત” now')
  expect(document.body.textContent).toContain('Time 2 of 3')
  escape()
  expect(all('stop')).toHaveLength(1)
  expect(screen()).toBe('Settings')
  tell({ type: 'recording', name: 'દોસ્ત', status: 'stopped', step: 0, steps: 0, text: '' })
  escape()
  expect(screen()).toBeUndefined()
  expect(document.activeElement).toBe(control('Settings'))
})

test('when RT needs one more recording, it says why', () => {
  open()
  tell({ type: 'recording', name: 'go', status: 'speak', step: 4, steps: 4, text: 'Once more, please.' })
  expect(document.body.textContent).toContain('Say “go” now')
  expect(document.body.textContent).toContain('Once more, please.')
  expect(document.body.textContent).toContain('Time 4 of 4')
})

test('after a failed recording the reason is shown and the name is kept for another try', () => {
  open()
  type('Name of the word to record', 'Dost')
  click('Record')
  tell({ type: 'recording', name: 'Dost', status: 'failed', step: 0, steps: 0, text: 'RT did not hear anything.' })
  expect(document.body.textContent).toContain('RT did not hear anything.')
  click('Record')
  expect(all('record_word')).toHaveLength(2)
})

test('without voice nothing can be recorded, and without the core nothing can be changed', () => {
  open({ voice: false })
  expect(control('Record').disabled).toBe(true)
  act(() => core.onConnection('lost', 1000))
  expect(document.querySelector<HTMLFieldSetElement>('dialog fieldset')!.disabled).toBe(true)
  expect(document.querySelector('dialog')!.textContent).toContain('RT is not running')
})

test('the settings about this PC are saved like the others', () => {
  open()
  click('Only ask before dangerous actions')
  expect(lastSave()).toEqual({ ...saved.settings, only_ask_if_dangerous: true })
  click('Only ask before dangerous actions')
  expect(control<HTMLInputElement>('Let RT see windows').checked).toBe(false)
  click('Let RT see windows')
  click('Open RT when Windows starts')
  expect(lastSave()).toEqual({ ...saved.settings, pictures_enabled: true, start_with_windows: true })
})

// ---------- Ringing reminders ----------

test('a ringing reminder does not take the focus, and clicks count only after half a second', () => {
  open()
  escape()
  const box = document.querySelector('textarea')!
  box.focus()
  tell({ ...book, reminders: [rang, daily] })
  expect(document.activeElement).toBe(box)
  pass(GUARD - 100)
  press(buttonOf('Done', rang.text))
  press(buttonOf('In 10 minutes', rang.text))
  expect(sent.filter((each) => each.type.endsWith('_reminder'))).toEqual([])
  pass(200)
  press(buttonOf('Done', rang.text))
  expect(all('remove_reminder')).toEqual([{ type: 'remove_reminder', id: 'r' }])
  expect(document.body.textContent).toContain(rang.text) // It stays until the core has really done it.
  tell(book)
  expect(document.querySelector('[aria-label="Reminders that rang"]')).toBeNull()
})

test('when another reminder rings or a question closes, the half second starts again', () => {
  open()
  escape()
  tell({ ...book, reminders: [rang] })
  pass(1000)
  const second = { ...rang, id: 's', text: 'Second' }
  tell({ ...book, reminders: [rang, second] })
  press(buttonOf('Done', rang.text))
  pass(1000)
  tell(question)
  pass(1000)
  tell({ type: 'approval_closed', id: 'q', approved: false })
  press(buttonOf('Done', rang.text))
  expect(all('remove_reminder')).toEqual([])
  pass(1000)
  press(buttonOf('In 10 minutes', 'Second'))
  expect(all('snooze_reminder')).toEqual([{ type: 'snooze_reminder', id: 's' }])
})

test('a reminder rings on top of Settings too, and screen readers hear it once, wherever the user is', () => {
  open()
  tell({ ...book, reminders: [rang] })
  expect(document.querySelector('dialog')!.contains(buttonOf('Done', rang.text))).toBe(true)
  const words = `Reminder: ${rang.text}`
  expect(document.querySelector('dialog')!.textContent).toContain(words)
  expect(told()).toEqual([words])
  tell({ ...book, reminders: [rang] }, question) // The same list again, for example after reconnecting.
  expect(told()).toEqual([]) // The question took the place of the old texts, without repeating them.
  tell({ ...book, reminders: [rang, { ...rang, id: 's', text: 'Second' }] })
  expect(document.querySelector('[role=alertdialog]')!.textContent).toContain('Reminder: Second')
  expect(told()).toEqual(['Reminder: Second'])
})

test('RT can ask how to go on while Settings are open, and says "say it" only while it listens', () => {
  open()
  tell({ type: 'choice', id: 'w', question: 'Which account?', choices: ['Home'], outside_text: false, expires_in: 180 })
  const settings = document.querySelector('dialog')!
  expect(settings.textContent).toContain('Which account?')
  expect(settings.textContent).toContain('Pick one, or type')
  tell({ type: 'state', state: 'listening' })
  expect(settings.textContent).toContain('Pick one, say it')
})

test('a click just after RT has asked does not reach the other controls', () => {
  open()
  escape()
  pass(1000)
  press(control('Lock the PC'))
  expect(all('use_pc')).toHaveLength(1)
  tell({ type: 'choice', id: 'w', question: 'Which account?', choices: ['Home'], outside_text: false, expires_in: 180 })
  press(control('Lock the PC'))
  expect(all('use_pc')).toHaveLength(1)
  pass(1000)
  press(control('Lock the PC'))
  expect(all('use_pc')).toHaveLength(2)
})

test('the bar of a conversation says how to end it with the wake word that the user has', () => {
  const bar = () => document.querySelector('[aria-label="Open conversation"]')!.textContent
  open({ settings: { ...saved.settings, wake_words: ['Jarvis'] } })
  tell({ type: 'talking', on: true })
  expect(bar()).toContain('“Jarvis off”')
  tell({ ...saved, settings: { ...saved.settings, wake_words: [] } })
  expect(bar()).not.toContain('off')
})

// ---------- The Notebook ----------

/** Open the Notebook, and wait until its buttons work. */
function openNotebook(changes: Partial<NotebookShown> = {}): void {
  open()
  escape()
  tell({ ...book, ...changes })
  click('Notebook')
  pass(1000)
}

test('the Notebook lists what is coming, and deletes one entry at a time', () => {
  openNotebook({ reminders: [rang, daily] })
  const list = document.querySelector('#screen-title')!.closest('dialog')!
  expect(list.textContent).toContain('08:00Every day')
  expect(buttonOf('Delete', rang.text)).toBeUndefined() // It rang, so it is above the list instead.
  press(buttonOf('Delete', 'Take the tablets'))
  expect(all('remove_reminder')).toEqual([{ type: 'remove_reminder', id: 'd' }])
  expect(document.activeElement!.textContent).toBe('Reminders') // The button will disappear.
  press(buttonOf('Delete', 'I park on level 3'))
  expect(all('forget_note')).toEqual([{ type: 'forget_note', id: 'n1' }])
  // The next note moves to where the deleted one was. A double click must not delete it as well.
  tell({ ...book, notes: book.notes.slice(1), reminders: [] })
  press(buttonOf('Delete', 'गाड़ी नीली है'))
  expect(all('forget_note')).toHaveLength(1)
})

test('a reminder that rings within the hour counts down, beside its time of day', () => {
  vi.setSystemTime(new Date('2026-12-26T14:59:50'))
  const tea: Reminder = { id: 't', text: 'Tea', at: '2026-12-26T15:00:00', repeat: 'never', rang: false }
  open()
  escape()
  tell({ ...book, reminders: [tea, daily] })
  const timers = () => [...document.querySelectorAll('circle[stroke-dashoffset]')]
  const left = () => 1 - Number(timers()[0]!.getAttribute('stroke-dashoffset'))
  expect(timers()).toHaveLength(1) // The tablets of tomorrow have none.
  expect(document.querySelector('[data-spot=reminders]')!.textContent).toContain('Today, 15:00')
  expect(left()).toBe(1) // Full, although it only has ten seconds.
  pass(5000)
  expect(left()).toBe(0.5)
  pass(6000)
  expect(left()).toBe(0) // It waits at zero until the core lets it ring.
})

test('an empty Notebook has one example in each language', () => {
  openNotebook({ notes: [], reminders: [] })
  const dialog = document.querySelector('dialog')!
  expect(dialog.querySelectorAll('[lang=gu]')).toHaveLength(1)
  expect(dialog.querySelectorAll('[lang=hi]')).toHaveLength(1)
  expect(dialog.textContent).toContain('They ring only while RT is open')
})

test('routines can be added, changed and deleted, and all other settings stay the same', () => {
  openNotebook()
  const first = saved.settings.routines[0]!
  type('Name of a new routine', ' good NIGHT ')
  type('What RT should do', 'Lock it')
  click('Add')
  expect(document.querySelector('dialog')!.textContent).toContain('There is already a routine called “good NIGHT”.')
  expect(all('save_settings')).toEqual([])
  type('Name of a new routine', ' કામ શરૂ ')
  click('Add')
  const added = { name: 'કામ શરૂ', steps: 'Lock it' }
  expect(lastSave()).toEqual({ ...saved.settings, routines: [first, added] })
  expect(control<HTMLInputElement>('Name of a new routine').value).toBe('')

  // The core has not answered yet, but the next change must already contain the first one.
  click('Change Good night')
  type('Name', 'Night')
  click('Save')
  expect(lastSave()?.routines).toEqual([{ ...first, name: 'Night' }, added])
  pass(1000)
  press(control('Delete Night'))
  expect(lastSave()?.routines).toEqual([added])
})

test('Escape leaves a changed routine first, and then the Notebook', () => {
  openNotebook()
  click('Change Good night')
  const field = document.activeElement as HTMLInputElement
  expect(field.value).toBe('Good night')
  act(() => void field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
  expect(screen()).toBe('Notebook')
  expect(document.activeElement!.textContent).toBe('Routines')
  escape()
  expect(screen()).toBeUndefined()
  expect(document.activeElement).toBe(control('Notebook'))
})

test('Escape does not lose the words of a new routine', () => {
  openNotebook()
  type('Name of a new routine', 'Good morning')
  const field = control<HTMLInputElement>('Name of a new routine')
  act(() => void field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
  expect(screen()).toBe('Notebook')
  expect(field.value).toBe('Good morning')
  expect(document.activeElement!.textContent).toBe('Routines')
  type('Name of a new routine', '') // An empty form does not hold the user back.
  act(() => void field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
  expect(screen()).toBeUndefined()
})

test('running a routine sends its name like typed text, and shows the main window', () => {
  openNotebook()
  press(control('Run Good night'))
  expect(all('text')).toEqual([{ type: 'text', text: 'Good night' }])
  expect(screen()).toBeUndefined()
})

test('with ten routines the form is gone, and the screen says why', () => {
  openNotebook()
  const routines = Array.from({ length: 10 }, (_, i) => ({ name: `Routine ${i}`, steps: 'Lock the PC' }))
  tell({ ...saved, settings: { ...saved.settings, routines } })
  expect(control('Add')).toBeUndefined()
  expect(document.querySelector('dialog')!.textContent).toContain('RT can keep 10 routines.')
})

// ---------- Beside RT: dials, the dock, routines, the AI and the colours ----------

/** Start the window as it is after connecting to a PC with a screen, speakers and a battery. */
function connected(changes: Partial<SettingsShown> = {}): void {
  open(changes)
  escape()
  tell(book, pc)
  pass(GUARD + 100)
  sent = []
}
const dial = () => document.querySelector<HTMLElement>('[role=slider]')!
/** Press a key on the volume dial. */
const key = (name: string) => act(() => void dial().dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true })))
const loud = () => dial().getAttribute('aria-valuenow')

test('the volume dial follows the hand at once, and the PC gets few messages but always the last value', () => {
  connected()
  for (let i = 0; i < 5; i++) key('ArrowUp')
  expect(loud()).toBe('70')
  expect(all('use_pc')).toEqual([{ type: 'use_pc', tool: 'set_volume', args: { percent: 62 } }])
  pass(100)
  expect(all('use_pc').map(({ args }) => args.percent)).toEqual([62, 70])
  tell({ ...pc, volume: 62 }) // The answer to the first message comes late. The dial must not jump back.
  expect(loud()).toBe('70')
  tell({ ...pc, volume: 70 })
  pass(TRUST)
  tell({ ...pc, volume: 30 }) // Now somebody presses the keys of the keyboard.
  expect(loud()).toBe('30')
})

test('if the PC does not follow, the dial goes back to the real volume', () => {
  connected()
  key('End')
  expect(loud()).toBe('100')
  pass(TRUST + 100)
  expect(loud()).toBe('60')
})

test('turning the dial of a muted PC turns the sound on first', () => {
  connected()
  tell({ ...pc, muted: true })
  expect(dial().getAttribute('aria-valuetext')).toBe('60%, muted')
  key('ArrowDown')
  expect(all('use_pc').map(({ tool, args }) => [tool, args])).toEqual([
    ['mute', { on: false }],
    ['set_volume', { percent: 58 }],
  ])
})

test('a PC without speakers or its own screen has no dials for them', () => {
  connected()
  expect(document.querySelector('[aria-label="Screen brightness"]')).not.toBeNull()
  tell({ ...pc, volume: null, brightness: null, battery: null })
  expect(dial()).toBeNull()
  expect(document.querySelector('[aria-label="Screen brightness"]')).toBeNull()
})

test('without the core, nothing beside RT can be used', () => {
  connected()
  act(() => core.onConnection('lost', 1000))
  key('ArrowUp')
  for (const name of ['Mute', 'Browser', 'Lock the PC', 'Start Good night']) expect(control(name).disabled).toBe(true)
  expect(sent).toEqual([])
})

test('the dock starts exactly these actions', () => {
  connected()
  for (const name of ['Browser', 'YouTube', 'Files', 'Calculator', 'Screenshot', 'Lock the PC']) press(control(name))
  expect(all('use_pc').map(({ tool, args }) => [tool, ...Object.values(args)])).toEqual([
    ['open_website', 'https://www.google.com'],
    ['open_website', 'https://www.youtube.com'],
    ['open_app', 'File Explorer'],
    ['open_app', 'Calculator'],
    ['take_screenshot'],
    ['lock_pc'],
  ])
})

test('a routine starts with one click, shows its present step, and can be stopped', () => {
  connected()
  press(control('Start Good night'))
  expect(all('text')).toEqual([{ type: 'text', text: 'Good night' }])
  tell({ type: 'message', role: 'user', text: 'Good night' }, { type: 'state', state: 'thinking' })
  const step = { type: 'action', id: 'a', tool: 'media_control', args: { action: 'play_pause' }, status: 'running', result: '' } as const
  tell({ type: 'state', state: 'acting' }, step)
  const area = () => control('End Good night').parentElement!.textContent
  expect(area()).toContain('Media: play pause')
  press(control('End Good night')) // Stopping works at once.
  expect(all('stop')).toHaveLength(1)
  tell({ type: 'state', state: 'idle' })
  expect(control('Start Good night').disabled).toBe(false)
})

test('choosing another AI puts it first and keeps the others behind it', () => {
  connected({ settings: { ...saved.settings, claude_code_enabled: true }, ready: { ...saved.ready, gemini: true } })
  tell({ type: 'provider', name: 'Claude Code', note: '' })
  click('Answered by Claude Code. Choose an AI')
  expect(control('Groq')).toBeUndefined() // It has no key, so it could not answer.
  click('Gemini')
  expect(lastSave()?.provider_order).toEqual(['gemini', 'claude_code', 'groq', 'xai', 'ollama'])
  expect(control('Answered by Gemini. Choose an AI')).toBeDefined()
  // If Gemini fails, RT says who really answered, and why.
  tell({ type: 'provider', name: 'Claude Code', note: 'Gemini reached its limit, so Claude Code is continuing.' })
  expect(control('Answered by Claude Code. Choose an AI')).toBeDefined()
  expect(document.body.textContent).toContain('Gemini reached its limit')
})

test('chosen colours are used at once and saved', () => {
  connected()
  expect(document.documentElement.dataset.colours).toBe('gulal')
  act(() => document.querySelector<HTMLInputElement>('input[aria-label=Peacock]')!.click())
  expect(document.documentElement.dataset.colours).toBe('peacock')
  expect(lastSave()).toEqual({ ...saved.settings, colours: 'peacock' })
  tell({ ...saved, settings: { ...saved.settings, colours: 'moonlight' } }) // Chosen in Settings of another window.
  pass(CONFIRM_WITHIN)
  expect(document.documentElement.dataset.colours).toBe('moonlight')
})

test('the question about a folder shows what RT counted there, and nothing for another folder', () => {
  connected()
  const look = {
    type: 'action', id: 'p', tool: 'preview_organise_folder', args: { folder: 'C:\\A' }, status: 'done',
    result: 'Images: 9 (a.png)\nHackers: 4 (b.txt)\nDocuments: 1 (Images: 5 (c.pdf)',
  } as const
  const ask = (folder: string): Approval => ({ ...question, id: folder, tool: 'organise_folder', args: { folder } })
  const dialog = () => document.querySelector('[role=alertdialog]')!
  tell(look, ask('C:\\A'))
  expect([...dialog().querySelectorAll('li')].map((each) => each.lastElementChild!.lastElementChild!.textContent)).toEqual(['Images', 'Documents'])
  expect(dialog().textContent).toContain('there were 10 files to sort')
  // In a low window, what comes last is out of sight. That must not be the reason why RT asks.
  expect(dialog().textContent!.indexOf('RT always asks')).toBeLessThan(dialog().textContent!.indexOf('10 files'))
  tell({ type: 'approval_closed', id: 'C:\\A', approved: false }, ask('C:\\B'))
  expect(dialog().querySelectorAll('li')).toHaveLength(0)
})

test('the question about a folder never shows old numbers', () => {
  connected()
  const look = { type: 'action', id: 'p', tool: 'preview_organise_folder', args: { folder: 'C:\\A' }, status: 'done', result: 'Images: 3 (a.png)' } as const
  const ask = (id: string): Approval => ({ ...question, id, tool: 'organise_folder', args: { folder: 'C:\\A' } })
  const tiles = () => document.querySelectorAll('[role=alertdialog] li').length
  const close = (id: string) => tell({ type: 'approval_closed', id, approved: false })
  tell(look, ask('one'))
  expect(tiles()).toBe(1)
  close('one')
  tell({ ...look, id: 'p2', status: 'failed', result: '' }, ask('two')) // The newest look found nothing out.
  expect(tiles()).toBe(0)
  close('two')
  tell({ ...look, id: 'p3' }, { type: 'state', state: 'idle' }, { type: 'state', state: 'thinking' }, ask('three')) // Another request.
  expect(tiles()).toBe(0)
})

test('a click that was meant for something else starts nothing beside RT', () => {
  connected()
  const nothing = (name: string) => {
    press(control(name))
    expect(sent).toEqual([])
  }
  tell({ ...book, reminders: [rang, daily] }) // The window comes forward by itself.
  nothing('Start Good night')
  tell(book)
  pass(GUARD + 100)
  tell({ type: 'state', state: 'listening' }) // RT heard its name, perhaps by mistake.
  nothing('Lock the PC')
  pass(GUARD + 100)
  tell({ type: 'state', state: 'idle' }) // When RT stops listening, nothing appears. So a click counts.
  press(control('Calculator'))
  expect(all('use_pc')).toHaveLength(1)
  sent = []
  tell(question)
  pass(GUARD + 100)
  press(control('No'))
  expect(all('answer')).toHaveLength(1)
  sent = []
  nothing('Lock the PC') // The second click of a double-click on "No".
  pass(GUARD + 100)
  press(control('Lock the PC'))
  expect(all('use_pc')).toHaveLength(1)
})

test('a key that is held down on the dock counts once', () => {
  connected()
  const down = (repeat: boolean) => {
    const event = new KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true })
    act(() => void control('Calculator').dispatchEvent(event))
    return event.defaultPrevented // The browser then does not press the button.
  }
  expect([down(false), down(true)]).toEqual([false, true])
})

test('stopping a routine works at once, also when something has just appeared', () => {
  connected()
  press(control('Start Good night'))
  tell({ type: 'message', role: 'user', text: 'Good night' }, { type: 'state', state: 'thinking' })
  tell({ ...book, reminders: [rang, daily] })
  press(control('End Good night'))
  expect(all('stop')).toHaveLength(1)
})

test('the mouse turns the volume dial like a real knob, and a click alone changes nothing', () => {
  connected()
  const knob = dial()
  knob.getBoundingClientRect = () => new DOMRect(0, 0, 200, 200)
  knob.setPointerCapture = () => {}
  const mouse = (type: string, clientX: number, clientY: number) => {
    const event = new MouseEvent(type, { bubbles: true, clientX, clientY })
    Object.defineProperty(event, 'timeStamp', { value: performance.now() })
    act(() => void knob.dispatchEvent(event))
  }
  mouse('pointerdown', 195, 100) // On the right edge, where 81 % would be.
  mouse('pointerup', 195, 100)
  expect(loud()).toBe('60')
  mouse('pointerdown', 195, 100)
  mouse('pointermove', 100, 195) // A quarter turn to the right.
  expect(loud()).toBe('91')
  mouse('pointermove', 100, 104) // So close to the middle, the hand means nothing.
  expect(loud()).toBe('91')
})

test('an example goes into the text box, and nothing is sent yet', () => {
  connected()
  press([...document.querySelectorAll<HTMLElement>('[aria-label=Examples] button')].find((each) => each.textContent === 'What is on my screen?')!)
  expect(document.querySelector('textarea')!.value).toBe('What is on my screen?')
  expect(sent).toEqual([])
})

test('the colours can be chosen in Settings too', () => {
  open()
  click('Moonlight')
  expect(lastSave()?.colours).toBe('moonlight')
})
