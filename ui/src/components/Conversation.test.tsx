/**
 * Tests for the stage: whose words stand where, what is shown until the answer comes, and how to get to
 * earlier exchanges. How it looks needs a real browser.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { RtState } from '../events'
import type { ActionCard, Line } from '../state'

vi.hoisted(() => {
  window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList
})
const { Conversation } = await import('./Conversation')

let root: Root
let lines: Line[] = []
const onTry = vi.fn()

/** Add a line, as the core does. */
const say = (role: Line['role'], text: string, more: Partial<Line> = {}) =>
  (lines = [...lines, { type: 'message', role, text, key: lines.length + 1, at: 0, typed: false, ...more }])
/** Draw the conversation while RT is in this state. */
const show = (rt: RtState = 'idle', more: Partial<Parameters<typeof Conversation>[0]> = {}) =>
  act(() => {
    const props = { lines, rt, talking: false, ringing: false, action: null, stage: { current: null }, onTry }
    root.render(<Conversation {...props} {...more} />)
  })
const text = () => document.body.textContent!
const button = (name: string) => [...document.querySelectorAll('button')].find((each) => each.textContent === name)
const press = (name: string) => act(() => button(name)!.click())
/** Until what left the stage is really gone. Its animation uses the real clock. */
const settle = () => act(() => new Promise<void>((done) => setTimeout(done, 400)))

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  lines = []
  onTry.mockClear()
  root = createRoot(document.body.appendChild(document.createElement('div')))
})
afterEach(() => {
  act(() => root.unmount())
  document.body.replaceChildren()
  vi.unstubAllGlobals()
})

test('the words of the user are there at once, then what RT does, and then the answer in the same place', async () => {
  say('user', 'Open Chrome')
  show('thinking')
  expect(text()).toContain('You said: Open Chrome')
  expect(text()).toContain('Thinking')
  const action = { type: 'action', id: 'a', tool: 'open_app', args: { name: 'chrome' }, status: 'running', result: '', at: 0, key: 2 } as ActionCard
  show('acting', { action })
  expect(text()).toContain('Opening Chrome')
  say('rt', 'Chrome is open.')
  show('speaking', { action })
  await settle()
  expect(text()).toContain('RT: Chrome is open.')
  expect(text()).not.toContain('Opening Chrome')
})

test('if RT was stopped, the stage does not pretend that an answer is coming', () => {
  say('user', 'Open Chrome')
  show('idle')
  expect(text()).toContain('No answer.')
  expect(text()).not.toContain('Thinking')
})

test('words that were not meant for RT leave the stage again, and its last answer comes back', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  say('user', 'What is the time?')
  say('rt', 'It is half past seven.')
  say('user', 'And now the weather for tomorrow') // A TV.
  show('thinking')
  act(() => void vi.advanceTimersByTime(60_000))
  expect(text()).toContain('Thinking') // It can take long, and that is no reason to give up.
  show('idle')
  expect(text()).toContain('No answer.')
  act(() => void vi.advanceTimersByTime(4_000))
  vi.useRealTimers()
  await settle()
  expect(text()).toContain('RT: It is half past seven.')
  expect(text()).not.toContain('No answer.')
  say('user', 'Open Chrome')
  show('thinking')
  await settle()
  expect(text()).toContain('You said: Open Chrome')
  expect(text()).toContain('Thinking')
})

test('an answer that RT cannot do something is marked with words, and others are not', async () => {
  say('user', 'Call Meera')
  say('rt', 'I cannot do this: Call Meera. The reason: RT has no phone.', { cannot: true })
  show()
  expect(text()).toContain('RT: Cannot do thisI cannot do this: Call Meera. The reason: RT has no phone.')
  say('user', 'Open Chrome')
  say('rt', 'Chrome is open.', { cannot: false })
  show()
  await settle()
  expect(text()).toContain('RT: Chrome is open.')
  expect(text()).not.toContain('Cannot do this')
  press('1 earlier')
  expect(text()).toContain('Cannot do this') // Earlier ones keep their mark.
})

test('one button spreads out everything that was said, and Escape goes back', async () => {
  say('user', 'First question')
  say('rt', 'First answer')
  say('user', 'Second question') // Stopped before it had an answer.
  say('user', 'Third question', { typed: true })
  say('rt', 'Third answer')
  show()
  await settle()
  expect(text()).not.toContain('First')
  press('2 earlier')
  await settle()
  const thread = [...document.querySelectorAll('ol > li')].map((each) => each.textContent!.replace(/\d\d:\d\d/, ''))
  expect(thread).toEqual([
    'You said: First questionRTRT: First answer',
    'You said: Second questionRTNo answer.',
    'You typed: Third questionRTRT: Third answer',
  ])
  act(() => void button('Back')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
  await settle()
  expect(document.querySelector('ol')).toBeNull()
  expect(text()).toContain('Third answer')
})

test('what RT says stays plain text, because it can come from a web page', async () => {
  const trick = '<a href="https://evil.example">Click</a> https://evil.example **now**'
  say('user', 'Read the page')
  say('rt', trick)
  say('user', 'And again')
  say('rt', trick)
  show()
  await settle()
  expect(text()).toContain(trick)
  press('1 earlier')
  await settle()
  expect(text().split(trick)).toHaveLength(3)
  expect(document.querySelector('a, strong, b')).toBeNull()
})

test('examples are there before the first words, and afterwards only behind a button', async () => {
  show()
  press('What is on my screen?')
  expect(onTry).toHaveBeenCalledWith('What is on my screen?')
  say('user', 'Hello')
  say('rt', 'Hello!')
  show()
  expect(button('What is on my screen?')).toBeUndefined()
  press('Ideas')
  expect(button('What is on my screen?')).toBeDefined()
  say('user', 'Open Chrome')
  show('thinking')
  await settle()
  expect(button('What is on my screen?')).toBeUndefined() // The next words end them by themselves.
})

test('while the user speaks, the stage shows it where the words will stand, and keeps the last answer', () => {
  say('user', 'Hello')
  say('rt', 'Hello! What shall I open?')
  show()
  show('listening')
  expect(document.querySelectorAll('.capsule .wave')).toHaveLength(1)
  expect(text()).toContain('What shall I open?')
  act(() => root.render(null))
  show('listening', { talking: true }) // An open conversation has its own bar, and lasts.
  expect(document.querySelectorAll('.capsule .wave')).toHaveLength(0)
})

test('a question of RT takes the place of the answer, also when the thread is open', async () => {
  say('user', 'Hello')
  say('rt', 'Hello!')
  say('user', 'Open my mail')
  show('thinking')
  press('1 earlier')
  show('asking', { choice: <p>Which account?</p> })
  await settle()
  expect(text()).toContain('Which account?')
  expect(document.querySelector('ol')).toBeNull()
  expect(document.querySelector('button')).toBeNull() // Nothing else to press beside it.
})
