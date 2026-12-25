/**
 * The live connection to RT's core.
 *
 * It proves who this window is, passes messages both ways, and reconnects by itself. The secret
 * stays in this file's memory: it is never logged, stored or shown.
 */
import { parseEvent, type ClientMessage, type RtEvent } from './events'
import type { Connection } from './state'

/** What the rest of the window can do with a connection. Demo mode offers the same three things. */
export interface Link {
  /** Send a message. Returns false if it could not be sent. */
  send(message: ClientMessage): boolean
  /** Reconnect now instead of waiting. */
  retry(): void
  /** Stop for good. */
  close(): void
}

/** Where a connection reports what happens. */
export interface Listener {
  onEvent(event: RtEvent): void
  onConnection(connection: Connection, retryAt: number | null): void
}

const FIRST_DELAY = 500
const LONGEST_DELAY = 10_000
const REFUSED = 1008 // The code rt/server.py uses when the secret is wrong.
const STABLE_AFTER = 3000 // A connection that lasted this long counts as working.

/**
 * Take the secret out of the page address (#token=...).
 *
 * It is removed at once so it cannot be seen on screen, copied with the address, or kept in the
 * browser's history.
 */
export function takeToken(): string | null {
  const token = new URLSearchParams(location.hash.slice(1)).get('token')
  if (location.hash) history.replaceState(null, '', location.pathname + location.search)
  return token
}

/** How long to wait before attempt number `failures`: 0.5 s, 1 s, 2 s, and so on up to 10 s. */
export function delayFor(failures: number): number {
  return Math.min(FIRST_DELAY * 2 ** (failures - 1), LONGEST_DELAY)
}

/** Connect to the core and stay connected until close() is called. */
export function connect(token: string | null, listener: Listener): Link {
  let socket: WebSocket | null = null
  let timer: ReturnType<typeof setTimeout> | undefined
  let failures = 0
  let closed = false

  /** Make one connection attempt. */
  function open(): void {
    clearTimeout(timer)
    listener.onConnection('connecting', null)
    const current = new WebSocket(`ws://${location.host}/ws`)
    socket = current
    let openedAt = Infinity

    current.onopen = () => {
      openedAt = performance.now()
      // The core closes the connection unless the secret arrives first.
      current.send(JSON.stringify({ type: 'hello', token }))
      listener.onConnection('open', null)
    }
    current.onmessage = (message: MessageEvent<unknown>) => {
      const event = typeof message.data === 'string' ? parseEvent(message.data) : null
      if (event) listener.onEvent(event)
    }
    current.onclose = ({ code }) => {
      // Ignore an old connection that was already replaced or closed on purpose.
      if (closed || socket !== current) return
      socket = null
      // The core makes a new secret each time it starts, so this one will never work again.
      if (code === REFUSED) {
        closed = true
        return listener.onConnection('refused', null)
      }
      // Only a connection that worked for a while resets the delay. Otherwise a core that keeps
      // crashing at start would be contacted twice a second.
      failures = performance.now() - openedAt > STABLE_AFTER ? 1 : failures + 1
      const delay = delayFor(failures)
      listener.onConnection('lost', performance.now() + delay)
      timer = setTimeout(open, delay)
    }
  }

  // Without a secret the core would refuse, so do not even try.
  if (token) open()
  else listener.onConnection('refused', null)

  return {
    send(message) {
      if (socket?.readyState !== WebSocket.OPEN) return false
      socket.send(JSON.stringify(message))
      return true
    },
    retry() {
      // Only useful while waiting. An attempt that is already running must not be doubled.
      if (token && !closed && socket === null) open()
    },
    close() {
      closed = true
      clearTimeout(timer)
      socket?.close()
    },
  }
}
