/**
 * Tests for the button that switches between the full and the small window.
 *
 * jsdom has no layout, so a pretend media query says which layout is on screen. Whether everything
 * fits in the top bar therefore needs a check in a real browser.
 */
import { readFileSync } from 'node:fs'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Link, Listener } from './connection'
import type { ClientMessage } from './events'

// The pretend media query. App.tsx asks for it as soon as it is loaded. Other questions, such as whether
// the user wants less movement, are always answered with no.
const query = vi.hoisted(() => {
  const query = { rule: '', matches: false, changed: () => {} }
  window.matchMedia = (rule) => {
    if (!rule.includes('width')) return { matches: false, addEventListener() {}, removeEventListener() {} } as unknown as MediaQueryList
    query.rule = rule
    return {
      get matches() {
        return query.matches
      },
      addEventListener: (_: string, listener: () => void) => (query.changed = listener),
      removeEventListener() {},
    } as unknown as MediaQueryList
  }
  return query
})
vi.mock('./orb/Orb', () => ({ Orb: () => null })) // jsdom cannot draw the animation.
const { App } = await import('./App')
const { startDemo } = await import('./demo')

const SMALL = 'Switch to the small window'
const FULL = 'Switch to the full window'

let root: Root
let core: Listener
let sent: ClientMessage[] = []
/** Connect the window to this test instead of a real core. */
const start = (listener: Listener): Link => {
  core = listener
  return { send: (message) => sent.push(message) > 0, retry() {}, close() {} }
}
const startStory = (listener: Listener) => startDemo(listener, '')

/** Find a button by its name for screen readers. */
const button = (name: string) => document.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)
const click = (name: string) => act(() => button(name)!.click())
/** Change the layout, as the core or the user does by resizing the window. */
const resize = (small: boolean) =>
  act(() => {
    query.matches = small
    query.changed()
  })

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} }) // jsdom has none, because it has no layout.
  vi.useFakeTimers()
  sent = []
  query.matches = false
  const place = document.createElement('div')
  document.body.replaceChildren(place)
  root = createRoot(place)
})
afterEach(() => {
  act(() => root.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

test('the button asks for the other size, also after the window was resized by hand', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  const same = button(SMALL)!
  same.focus()
  click(SMALL)
  expect(sent).toEqual([{ type: 'resize', small: true }])
  // The core did not resize the window yet, or could not. The button must not pretend that it did.
  expect(button(FULL)).toBeNull()

  resize(true)
  expect(button(SMALL)).toBeNull()
  expect(document.activeElement).toBe(button(FULL)) // The keyboard focus stays on the button.
  expect(button(FULL)).toBe(same)
  click(FULL)
  expect(sent.at(-1)).toEqual({ type: 'resize', small: false })

  resize(false) // By hand this time, without the button.
  click(SMALL)
  expect(sent.at(-1)).toEqual({ type: 'resize', small: true })
})

test('without the core the button is turned off, because nothing can resize the window', () => {
  act(() => root.render(<App demo={false} start={start} />))
  expect(button(SMALL)!.disabled).toBe(true)
  act(() => core.onConnection('open', null))
  expect(button(SMALL)!.disabled).toBe(false)
  act(() => core.onConnection('lost', 1000))
  expect(button(SMALL)!.disabled).toBe(true)
})

test('the demo says that it cannot resize, and how to see the other layout', () => {
  act(() => root.render(<App demo start={startStory} />))
  const problems = () => document.querySelector('[role=alert]')!.textContent
  click(SMALL)
  expect(problems()).toBe('The demo cannot resize this window. Make it smaller yourself to see the small view.')
  resize(true)
  click(FULL)
  expect(problems()).toContain('Make it bigger yourself to see the full view.')
})

test('App.tsx and the styles use the same rule for the small layout', () => {
  const styles = readFileSync('src/style.css', 'utf8').replace(/\s+/g, ' ')
  expect(styles).toContain(`@custom-variant compact { @media ${query.rule} {`)
})

test('the small window shows one ringing reminder at a time, and how many wait', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  const reminder = (text: string) => ({ id: text, text, at: '2026-12-26T15:00:00', repeat: 'never' as const, rang: true })
  act(() => core.onEvent({ type: 'notebook', notes: [], reminders: ['One', 'Two', 'Three'].map(reminder) }))
  const panel = () => document.querySelector('[aria-label="Reminders that rang"]')!
  expect(panel().querySelectorAll('li')).toHaveLength(3)
  resize(true)
  expect(panel().querySelectorAll('li')).toHaveLength(1)
  expect(panel().textContent).toContain('One')
  expect(panel().textContent).toContain('2 more')
})

test('the conversation button turns it on and off, and shows what the core says', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  const bar = () => document.querySelector('[aria-label="Open conversation"]')
  click('Keep listening')
  expect(sent).toEqual([{ type: 'talk', on: true }])
  expect(button('Keep listening')!.ariaPressed).toBe('false') // The core has not turned it on yet.
  expect(bar()).toBeNull()
  act(() => core.onEvent({ type: 'talking', on: true }))
  expect(button('Keep listening')!.ariaPressed).toBe('true')
  expect(bar()!.textContent).not.toContain('off') // No wake word is known yet.
  click('Keep listening')
  act(() => bar()!.querySelector('button')!.click())
  expect(sent.slice(1)).toEqual([
    { type: 'talk', on: false },
    { type: 'talk', on: false },
  ])
})

test('a choice is sent by its number and name, but not by a click in the first half second', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  act(() => core.onEvent({ type: 'choice', id: 'w', question: 'Which account?', choices: ['Home', 'Work'], outside_text: true, expires_in: 180 }))
  const work = () => [...document.querySelectorAll('ol button')].find((each) => each.textContent!.includes('2Work')) as HTMLButtonElement
  const press = () => act(() => work().dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 })))
  press()
  expect(sent).toEqual([])
  act(() => vi.advanceTimersByTime(600))
  press()
  expect(sent).toEqual([{ type: 'choose', id: 'w', text: 'Work' }])
  act(() => core.onEvent({ type: 'choice_closed', id: 'w' }))
  expect(work()).toBeUndefined()
})

test('while RT asks, the window warns about secrets and still shows that RT hears everything', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  act(() => core.onEvent({ type: 'talking', on: true }))
  const ask = (id: string, outside_text: boolean) =>
    act(() => core.onEvent({ type: 'choice', id, question: 'Which?', choices: [], outside_text, expires_in: 180 }))
  ask('a', true)
  expect(document.body.textContent).toContain('Never tell it a password')
  expect(document.querySelector('[aria-label="Open conversation"]')).not.toBeNull()
  ask('b', false)
  expect(document.body.textContent).not.toContain('Never tell it a password')
})

test('a question comes to the front, also when the user is looking at another tab', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  act(() => core.onEvent({ type: 'state', state: 'thinking' }))
  const talk = () => document.querySelector('main')!.classList.contains('flex')
  act(() => document.querySelector<HTMLElement>('[data-tab-of=day]')!.click())
  expect(talk()).toBe(false)
  act(() => core.onEvent({ type: 'choice', id: 'w', question: 'Which?', choices: ['Home'], outside_text: false, expires_in: 180 }))
  expect(talk()).toBe(true)
})

test('typed words are marked as typed, and later spoken ones are not', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  const box = document.querySelector('textarea')!
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(box, 'Open Chrome ')
    box.dispatchEvent(new Event('input', { bubbles: true }))
  })
  click('Send')
  expect(sent).toEqual([{ type: 'text', text: 'Open Chrome' }])
  const heard = () => act(() => core.onEvent({ type: 'message', role: 'user', text: 'Open Chrome' }))
  heard()
  expect(document.body.textContent).toContain('You typed: Open Chrome')
  heard()
  expect(document.body.textContent).toContain('You said: Open Chrome')
})

test('typed words answer the question, and the text box says so', () => {
  act(() => root.render(<App demo={false} start={start} />))
  act(() => core.onConnection('open', null))
  act(() => core.onEvent({ type: 'choice', id: 'w', question: 'What is the file called?', choices: [], outside_text: false, expires_in: 180 }))
  expect(document.querySelector('[aria-label="Type your answer for RT"]')).not.toBeNull()
  expect(document.querySelector('[aria-label="Type a command for RT"]')).toBeNull()
})
