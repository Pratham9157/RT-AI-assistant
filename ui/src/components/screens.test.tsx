/**
 * Tests for Settings, the Notebook and ringing reminders inside the whole window, with a pretend core.
 *
 * jsdom has no modal dialogs, so a small stand-in remembers which one was opened last. Real focus
 * and stacking therefore need a check in a real browser.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Link, Listener } from '../connection'
import type { Approval, ClientMessage, NotebookShown, Reminder, RtEvent, SettingsShown } from '../events'

// App.tsx asks for the window's size as soon as it is loaded, which jsdom cannot answer.
vi.hoisted(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
})
vi.mock('../orb/Orb', () => ({ Orb: () => null })) // jsdom cannot draw the orb.
const { App, CONFIRM_WITHIN } = await import('../App')
const { GUARD } = await import('./useStill')

const saved: SettingsShown = {
  type: 'settings',
  settings: {
    provider_order: ['claude_code', 'gemini', 'groq', 'xai', 'ollama'],
    claude_code_enabled: false,
    wake_word_enabled: false,
    wake_words: ['RT'],
    voice_replies: true,
    voice: 'female',
    language: 'auto',
    routines: [{ name: 'Good night', steps: 'Lock the PC' }],
    pictures_enabled: false,
    start_with_windows: false,
  },
  ready: { claude_code: true, gemini: false, groq: false, xai: false, ollama: false },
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
const question: Approval = { type: 'approval', id: 'q', tool: 'delete_file', args: {}, reason: 'risky', expires_in: 30 }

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
  expect(control<HTMLInputElement>('Female').checked).toBe(true)
  click('Male')
  expect(all('save_settings')).toEqual([{ type: 'save_settings', settings: { ...others, voice: 'male' } }])
  expect(control<HTMLInputElement>('Male').checked).toBe(true)
  expect(control<HTMLInputElement>('हिन्दी').checked).toBe(true) // The two groups do not affect each other.
})

test('without spoken replies the voice cannot be changed, and the screen says why', () => {
  open()
  const about = () => document.querySelector('#speaker-about')!.textContent
  expect(about()).toBe('Both speak Hindi, Gujarati and English.')
  click('Spoken replies')
  expect(about()).toBe('Turn on spoken replies to choose a voice.')
  click('Male')
  expect(lastSave()).toEqual({ ...saved.settings, voice_replies: false }) // Still the save of the switch.
  expect(control<HTMLInputElement>('Female').checked).toBe(true) // The earlier choice is kept.
  click('Spoken replies')
  click('Male')
  expect(lastSave()).toEqual({ ...saved.settings, voice: 'male' })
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

test('the two new settings are saved like the others', () => {
  open()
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

test('an answer that RT cannot do something is marked with words, and others are not', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => {
    core.onConnection('open', null)
    core.onEvent({ type: 'message', role: 'rt', text: 'Chrome is open.', cannot: false })
    core.onEvent({ type: 'message', role: 'rt', text: 'I cannot do this: Call Meera. The reason: RT has no phone.', cannot: true })
  })
  const lines = [...document.querySelectorAll('li')].map((line) => line.textContent)
  expect(lines).toEqual(['RTChrome is open.', 'RTCannot do thisI cannot do this: Call Meera. The reason: RT has no phone.'])
})
