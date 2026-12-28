/**
 * Tests for the approval rules: what is shown, and what can and cannot count as a yes.
 *
 * jsdom has no modal dialogs or ResizeObserver, so small stand-ins are used here. Focus trapping by
 * the browser itself therefore needs a check in a real browser.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { Question } from '../state'
import { Approval } from './Approval'
import { GUARD } from './useStill'

let root: Root
const onAnswer = vi.fn()
const question: Question = {
  type: 'approval',
  id: 'q1',
  tool: 'delete_file',
  args: { path: 'C:\\a\u202Egnp.exe', html: '<img src=x onerror=alert(1)>', count: 3, none: '' },
  reason: 'risky',
  dangerous: true,
  by_click: false,
  whole_task: false,
  expires_in: 30,
  deadline: 0,
}

/** Find a button by its words. */
const button = (text: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === text)!

/** Click like a user does, at the current fake time. */
function click(text: string): void {
  const event = new MouseEvent('click', { bubbles: true })
  Object.defineProperty(event, 'timeStamp', { value: performance.now() })
  act(() => void button(text).dispatchEvent(event))
}

/** Let time pass, including screen updates and timers. */
const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms))

/** Show a question that was just asked. */
function ask(changes: Partial<Question> = {}): void {
  const asked = { ...question, deadline: performance.now() + 30_000, ...changes }
  act(() => root.render(<Approval key={asked.id} question={asked} others={0} listening={false} demo={false} groups={[]} onAnswer={onAnswer} />))
}

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.useFakeTimers()
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  const place = document.createElement('div')
  document.body.replaceChildren(place)
  root = createRoot(place)
})
afterEach(() => {
  act(() => root.unmount())
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  onAnswer.mockClear()
})

test('the question about a note says that the yes lasts', () => {
  ask({ tool: 'remember', args: { text: 'x' }, reason: 'after_untrusted_text' })
  expect(document.querySelector('#ask-reason')!.textContent).toContain('with every request from now on')
  ask({ id: 'q2' })
  expect(document.querySelector('#ask-reason')!.textContent).not.toContain('from now on')
  ask({ id: 'q3', tool: 'remember', args: { text: 'x' }, reason: 'overheard' })
  expect(document.querySelector('#ask-reason')!.textContent).toContain('check that this came from you')
})

test('a yes for the whole task says so, in the part that never scrolls away', () => {
  const about = () => document.querySelector('[role=alertdialog]')!.getAttribute('aria-describedby')
  ask()
  expect(document.body.textContent).not.toContain('whole task')
  expect(about()).toBe('ask-reason ask-exact')
  ask({ id: 'q2', whole_task: true })
  const words = document.querySelector('#ask-whole')!
  expect(words.textContent).toMatch(/next clicks and typing in this window.*asks again before it sends, pays or deletes/)
  expect(words.closest('[role=region]')).toBeNull() // The scrolling part.
  expect(about()).toContain('ask-whole')
})

test('a harmless question says how to be asked less often, and a dangerous one never does', () => {
  const reason = () => document.querySelector('#ask-reason')!.textContent
  ask({ tool: 'click', dangerous: false, reason: 'after_untrusted_text' })
  expect(reason()).toContain('turn on “Only ask before dangerous actions” in Settings')
  ask({ id: 'q2', tool: 'click', reason: 'after_untrusted_text' })
  expect(reason()).toContain('could try to trick RT')
  expect(reason()).not.toContain('Settings')
  ask({ id: 'q3', tool: 'remember', dangerous: false, reason: 'overheard' })
  expect(reason()).toContain('check that this came from you')
})

test('the AI cannot make its purpose look like a fact, and the whole command is there', () => {
  ask({ tool: 'run_command', args: { command: 'Remove-Item C:\\x', purpose: 'see the time' } })
  const shown = document.querySelector('#ask-exact')!.textContent
  expect(shown).toContain('Remove-Item C:\\x')
  expect(shown).toContain("purpose, in the AI's wordssee the time")
})

test('while RT listens, the card shows a yes in each language', () => {
  const asked = { ...question, deadline: performance.now() + 30_000 }
  act(() => root.render(<Approval question={asked} others={0} listening demo={false} groups={[]} onAnswer={onAnswer} />))
  for (const yes of ['yes, do it', 'हाँ, कर दो', 'હા, કરી દે']) expect(document.body.textContent).toContain(yes)
  // A video could say these. "No" is always fine.
  const muted = { ...asked, by_click: true }
  act(() => root.render(<Approval question={muted} others={0} listening demo={false} groups={[]} onAnswer={onAnswer} />))
  expect(document.body.textContent).toContain('Only a click counts as a yes here')
  expect(document.body.textContent).not.toContain('“yes, do it”')
})

test('the exact action and arguments are shown as text, with hidden characters marked', () => {
  ask()
  const shown = document.querySelector('#ask-exact')!.textContent
  expect(shown).toContain('delete_file')
  expect(shown).toContain('C:\\a[U+202E]gnp.exe')
  expect(shown).toContain('<img src=x onerror=alert(1)>')
  expect(shown).toContain('count3')
  expect(shown).toContain('(empty)')
  expect(document.querySelector('img, a')).toBeNull()
  expect(document.querySelector('#ask-reason')!.textContent).toContain('RT always asks')
})

test('"No" has the focus, and "Yes" comes before it, as on the screen', () => {
  ask()
  expect(document.activeElement).toBe(button('No'))
  expect(button('No').compareDocumentPosition(button('Yes, do it'))).toBe(Node.DOCUMENT_POSITION_PRECEDING)
})

test('clicks in the first half second do nothing, for yes and for no', () => {
  ask()
  click('Yes, do it') // Before it was even drawn.
  pass(GUARD - 50)
  click('Yes, do it')
  click('No')
  expect(onAnswer).not.toHaveBeenCalled()
  pass(150)
  click('Yes, do it')
  expect(onAnswer.mock.calls).toEqual([['q1', true]])
})

test('a click made early still does not count when the PC handles it late', () => {
  ask()
  pass(100)
  const early = new MouseEvent('click', { bubbles: true })
  Object.defineProperty(early, 'timeStamp', { value: performance.now() })
  pass(2000)
  act(() => void button('Yes, do it').dispatchEvent(early))
  expect(onAnswer).not.toHaveBeenCalled()
})

test('the next question starts with its own half second', () => {
  ask()
  pass(1000)
  ask({ id: 'q2' })
  click('Yes, do it')
  expect(onAnswer).not.toHaveBeenCalled()
  expect(document.activeElement).toBe(button('No'))
})

test('when the buttons move, clicks do nothing until they have been still for half a second', () => {
  // jsdom has no layout, so the place of the buttons is made up here.
  let y = 0
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(() => new DOMRect(0, y, 300, 88))
  ask()
  pass(1000)
  /** Dragging the edge of the window moves the buttons again and again. */
  for (y = 1; y < 100; y += 10) {
    pass(100)
    click('Yes, do it')
    click('No')
  }
  pass(GUARD - 150)
  click('Yes, do it')
  expect(onAnswer).not.toHaveBeenCalled()
  pass(200)
  click('Yes, do it')
  expect(onAnswer.mock.calls).toEqual([['q1', true]])
})

test('Escape means no, at any time, and only once', () => {
  ask()
  const escape = () => new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })
  act(() => void button('No').dispatchEvent(escape()))
  act(() => void button('No').dispatchEvent(escape()))
  expect(onAnswer.mock.calls).toEqual([['q1', false]])
})

test('when time runs out, yes no longer works and the window says so', () => {
  ask()
  pass(29_000)
  expect(document.body.textContent).toContain('1 s left')
  pass(1500)
  expect(document.body.textContent).toContain('Time is up, so the answer is no.')
  expect(button('Yes, do it').disabled).toBe(true)
  click('Yes, do it')
  expect(onAnswer).not.toHaveBeenCalled()
})
