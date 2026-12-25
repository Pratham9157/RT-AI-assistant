/**
 * Tests for the Settings screen inside the whole window, with a pretend core.
 *
 * jsdom has no modal dialogs, so a small stand-in remembers which one was opened last. Real focus
 * and stacking therefore need a check in a real browser.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Link, Listener } from '../connection'
import type { Approval, ClientMessage, RtEvent, SettingsShown } from '../events'

// App.tsx asks for the window's size as soon as it is loaded, which jsdom cannot answer.
vi.hoisted(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
})
vi.mock('../orb/Orb', () => ({ Orb: () => null })) // jsdom cannot draw the orb.
const { App, CONFIRM_WITHIN } = await import('../App')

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
  },
  ready: { claude_code: true, gemini: false, groq: false, xai: false, ollama: false },
  recorded_words: [],
  voice: true,
  first_run: false,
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
const escape = () =>
  act(() => void document.querySelector('dialog')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
const screen = () => document.querySelector('#settings-title')?.textContent

/** Type into a field like a user, so React notices. */
function type(name: string, text: string): void {
  const field = control<HTMLInputElement>(name)
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, text)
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
  expect(stack.map((dialog) => dialog.getAttribute('aria-labelledby'))).toEqual(['settings-title', 'ask-title'])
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
  expect(stack.map((dialog) => dialog.getAttribute('aria-labelledby'))).toEqual(['settings-title', 'ask-title'])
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
