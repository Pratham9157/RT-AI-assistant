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
