/** Tests for how each message from the core changes the window. */
import { expect, test } from 'vitest'
import { parseEvent, type Action, type Approval, type Choice, type Level, type Reminder, type RtEvent } from './events'
import { exchangesOf, newestAction, reduce, START, type Input, type WindowState } from './state'

const event = (e: Exclude<RtEvent, Level>, now = 0): Input => ({ kind: 'event', event: e, now })
const open: Input = { kind: 'connection', connection: 'open', retryAt: null }
const lost: Input = { kind: 'connection', connection: 'lost', retryAt: 500 }
const running: Action = { type: 'action', id: 'a', tool: 'open_app', args: { name: 'chrome' }, status: 'running', result: '' }
const question: Approval = { type: 'approval', id: 'q', tool: 'delete_file', args: {}, reason: 'risky', dangerous: true, by_click: false, whole_task: false, expires_in: 30 }

const which: Choice = { type: 'choice', id: 'w', question: 'Which account?', choices: ['Home', 'Work'], outside_text: false, expires_in: 180 }

/** Apply several inputs in order. */
const after = (...inputs: Input[]): WindowState => inputs.reduce(reduce, START)

test('the same action id updates the same card', () => {
  const state = after(open, event(running), event({ ...running, id: 'b' }), event({ ...running, status: 'done', result: 'Open.' }))
  expect(state.actions.map((a) => [a.id, a.status, a.result])).toEqual([
    ['a', 'done', 'Open.'],
    ['b', 'running', ''],
  ])
  expect(state.announcements.at(-1)?.text).toBe('Opening Chrome: Done')
})

test('a card cannot keep running once RT is idle, because the core sends no result after Stop', () => {
  expect(after(open, event(running), event({ type: 'state', state: 'idle' })).actions[0]?.status).toBe('ended')
  expect(after(open, event(running), event({ type: 'state', state: 'thinking' })).actions[0]?.status).toBe('running')
})

test('what the user did by hand is not taken for the result of the next request', () => {
  const idle = after(open, event(running), event({ ...running, status: 'done' }))
  expect(newestAction(idle)?.id).toBe('a')
  const asked = reduce(idle, event({ type: 'state', state: 'thinking' }))
  expect(newestAction(asked)).toBeNull()
  const acting = [event({ ...running, id: 'b' }), event({ type: 'state', state: 'acting' })].reduce(reduce, asked)
  expect(newestAction(acting)?.id).toBe('b') // Its own actions count, whatever RT does in between.
})

test('questions wait in order, are not doubled, and close by id', () => {
  const two = after(open, event(question, 1000), event({ ...question, id: 'r' }), event(question, 9000))
  expect(two.questions.map((q) => q.id)).toEqual(['q', 'r'])
  expect(two.questions[0]?.deadline).toBe(31_000)
  expect(reduce(two, event({ type: 'approval_closed', id: 'q', approved: false })).questions.map((q) => q.id)).toEqual(['r'])
  expect(reduce(two, { kind: 'answered', id: 'q' }).questions.map((q) => q.id)).toEqual(['r'])
})

test('losing the core removes questions, ends cards, and is announced once', () => {
  const state = after(open, event(running), event(question), event({ type: 'state', state: 'listening' }), lost)
  expect(state).toMatchObject({ connection: 'lost', rt: 'idle', questions: [] })
  expect(state.actions[0]?.status).toBe('ended')
  // A retry keeps saying "lost", so the notice does not blink.
  const retry = reduce(state, { kind: 'connection', connection: 'connecting', retryAt: null })
  expect(retry.connection).toBe('lost')
  const words = reduce(retry, lost).announcements.map((a) => a.text)
  expect(words).toEqual(['Listening', 'Disconnected from RT.'])
})

test('replies are announced, and lines typed by the user are not', () => {
  const state = after(
    open,
    event({ type: 'message', role: 'user', text: 'ક્રોમ ખોલો' }),
    event({ type: 'message', role: 'rt', text: 'ખુલી ગયું' }),
  )
  expect(state.lines.map((l) => l.text)).toEqual(['ક્રોમ ખોલો', 'ખુલી ગયું'])
  expect(state.announcements.map((a) => a.text)).toEqual(['ખુલી ગયું'])
})

test('lines are put together in pairs, also when an answer or a question is missing', () => {
  const said = [['rt', 'Downloading'], ['user', 'A'], ['user', 'B'], ['rt', 'b'], ['rt', 'Ready']] as const
  const state = after(...said.map(([role, text]) => event({ type: 'message', role, text })))
  const pairs = exchangesOf(state.lines).map(({ asked, answer }) => [asked?.text, answer?.text])
  expect(pairs).toEqual([[undefined, 'Downloading'], ['A', undefined], ['B', 'b'], [undefined, 'Ready']])
})

test('problems stay until closed, and a repeated one is not shown twice', () => {
  const state = after(open, ...['A', 'B', 'A'].map((text) => event({ type: 'error', text })))
  expect(state.problems.map((p) => p.text)).toEqual(['B', 'A'])
  expect(reduce(state, { kind: 'dismiss', key: state.problems[0]!.key }).problems.map((p) => p.text)).toEqual(['A'])
})

test('unknown or broken messages are ignored', () => {
  for (const raw of ['', 'nope', 'null', '[]', '{}', '{"type":"new_thing"}', '{"type":"constructor"}']) {
    expect(parseEvent(raw)).toBeNull()
  }
  expect(parseEvent('{"type":"state","state":"idle"}')).toEqual({ type: 'state', state: 'idle' })
})

test('a reminder is announced once each time it rings, not after an update or a reconnect', () => {
  const tea: Reminder = { id: 't', text: 'Tea', at: '2026-12-26T15:00:00', repeat: 'never', rang: true }
  const later: Reminder = { ...tea, id: 'l', text: 'Later', rang: false }
  const list = (...reminders: Reminder[]) => event({ type: 'notebook', notes: [], reminders })
  const state = after(open, list(tea, later), list(tea), lost, open, list(tea, later))
  expect(state.announcements.map((a) => a.text)).toEqual(['Reminder: Tea', 'Disconnected from RT.'])
  // After "In 10 minutes" it rings again, at another time.
  const again = [list({ ...tea, rang: false }), list({ ...tea, at: '2026-12-26T15:10:00' })].reduce(reduce, state)
  expect(again.announcements.map((a) => a.text).at(-1)).toBe('Reminder: Tea')
  expect(again.announcements).toHaveLength(3)
})

test('RT asks one thing at a time, reads it out with its numbers, and closes only that one', () => {
  const asked = after(open, event(which))
  expect(asked.choice).toEqual(which)
  expect(asked.announcements.at(-1)?.text).toBe('Which account? 1: Home 2: Work')
  const next = [event({ type: 'choice_closed', id: 'w' }), event({ ...which, id: 'x' })].reduce(reduce, asked)
  expect(next.choice?.id).toBe('x')
  expect(reduce(next, event({ type: 'choice_closed', id: 'w' })).choice?.id).toBe('x') // Late news about the old one.
  expect(reduce(next, event({ type: 'choice_closed', id: 'x' })).choice).toBeNull()
})

test('an open conversation is announced once, and then not at every sentence', () => {
  const on = after(open, event({ type: 'talking', on: true }), event({ type: 'talking', on: true }))
  const heard = [event({ type: 'state', state: 'listening' }), event({ type: 'state', state: 'idle' })].reduce(reduce, on)
  // The microphone would hear the screen reader say "Listening", and the window must not jump forward.
  expect(heard.announcements.map((a) => a.text)).toEqual(['Conversation on. RT hears everything.'])
  expect(heard.calls).toBe(0)
  expect(reduce(heard, event({ type: 'talking', on: false })).announcements.at(-1)?.text).toBe('Conversation off.')
})

test('without the core the window never claims that RT still hears or asks', () => {
  expect(after(open, event({ type: 'talking', on: true }), event(which), lost)).toMatchObject({ talking: false, choice: null })
})
