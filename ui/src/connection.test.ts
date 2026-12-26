/** Tests for the connection to the core, and that the demo never makes one. */
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { connect, delayFor, takeToken, type Link } from './connection'
import { startDemo } from './demo'

/** A stand-in for the browser's WebSocket that records what happens. */
class FakeSocket {
  static readonly OPEN = 1
  static all: FakeSocket[] = []
  readyState = 0
  sent: string[] = []
  onopen?: () => void
  onmessage?: (message: { data: string }) => void
  onclose?: (event: { code: number }) => void
  constructor(readonly url: string) {
    FakeSocket.all.push(this)
  }
  send(text: string) {
    this.sent.push(text)
  }
  close() {
    this.readyState = 3
  }
  /** Pretend the core accepted the connection. */
  accept() {
    this.readyState = 1
    this.onopen?.()
  }
  /** Pretend the connection ended. */
  end(code = 1006) {
    this.readyState = 3
    this.onclose?.({ code })
  }
}

let link: Link | undefined
const listener = { onEvent: vi.fn(), onConnection: vi.fn() }

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('WebSocket', FakeSocket)
  FakeSocket.all = []
})
afterEach(() => {
  link?.close()
  link = undefined
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

test('the secret is read once and removed from the address', () => {
  history.replaceState(null, '', '/?demo#token=s3cret')
  expect(takeToken()).toBe('s3cret')
  expect(location.href).not.toContain('s3cret')
  expect(location.search).toBe('?demo')
  expect(takeToken()).toBeNull()
})

test('the secret is sent first, and events are passed on', () => {
  link = connect('s3cret', listener)
  const [socket] = FakeSocket.all
  expect(socket!.url).toBe(`ws://${location.host}/ws`)
  expect(link.send({ type: 'stop' })).toBe(false) // Not connected yet.
  socket!.accept()
  expect(link.send({ type: 'text', text: 'ખોલો' })).toBe(true)
  expect(socket!.sent.map((s) => JSON.parse(s))).toEqual([
    { type: 'hello', token: 's3cret' },
    { type: 'text', text: 'ખોલો' },
  ])
  socket!.onmessage!({ data: '{"type":"level","value":0.5}' })
  socket!.onmessage!({ data: 'broken' })
  expect(listener.onEvent.mock.calls).toEqual([[{ type: 'level', value: 0.5 }]])
})

test('it reconnects with growing delays', () => {
  expect([1, 2, 3, 4, 5, 6, 60].map(delayFor)).toEqual([500, 1000, 2000, 4000, 8000, 10_000, 10_000])
  link = connect('s3cret', listener)
  FakeSocket.all[0]!.end()
  vi.advanceTimersByTime(499)
  expect(FakeSocket.all).toHaveLength(1)
  vi.advanceTimersByTime(1)
  expect(FakeSocket.all).toHaveLength(2)
  // This one opens but fails at once, so the delay must keep growing.
  FakeSocket.all[1]!.accept()
  FakeSocket.all[1]!.end()
  vi.advanceTimersByTime(999)
  expect(FakeSocket.all).toHaveLength(2)
  link.retry() // "Try now" does not wait, and does not leave a second attempt behind.
  link.retry()
  vi.advanceTimersByTime(60_000)
  expect(FakeSocket.all).toHaveLength(3)
})

test('it stops trying when the secret is refused or missing', () => {
  link = connect('old', listener)
  FakeSocket.all[0]!.accept()
  FakeSocket.all[0]!.end(1008)
  vi.advanceTimersByTime(60_000)
  link.retry()
  connect(null, listener).retry()
  expect(FakeSocket.all).toHaveLength(1)
  expect(listener.onConnection).toHaveBeenLastCalledWith('refused', null)
})

test('closing stops reconnecting', () => {
  link = connect('s3cret', listener)
  FakeSocket.all[0]!.end()
  link.close()
  vi.advanceTimersByTime(60_000)
  expect(FakeSocket.all).toHaveLength(1)
})

test('the demo shows every state and event type, and never connects', async () => {
  link = startDemo(listener, '')
  await vi.advanceTimersByTimeAsync(180_000)
  const events = listener.onEvent.mock.calls.map(([event]) => event)
  expect(new Set(events.map((e) => e.type))).toEqual(
    new Set(['state', 'message', 'action', 'approval', 'notebook', 'approval_closed', 'level', 'provider', 'error', 'settings', 'pc', 'choice', 'choice_closed', 'talking']),
  )
  expect(new Set(events.filter((e) => e.type === 'state').map((e) => e.state))).toEqual(
    new Set(['idle', 'listening', 'thinking', 'acting', 'asking', 'speaking']),
  )
  expect(new Set(events.filter((e) => e.type === 'action').map((e) => e.status))).toEqual(
    new Set(['running', 'done', 'failed', 'denied']),
  )
  expect(new Set(events.filter((e) => e.type === 'approval').map((e) => e.reason))).toEqual(
    new Set(['risky', 'after_untrusted_text']),
  )
  expect(listener.onConnection.mock.calls).toEqual([['demo', null]])
  expect(FakeSocket.all).toHaveLength(0)
})
