/** Keeps a list scrolled to its newest item, unless the user scrolled up to read something. */
import { useLayoutEffect, useRef, type RefObject } from 'react'

/**
 * Attach the returned ref to a scrolling element. `items` is whatever the list shows, and `room` is anything
 * that changes how much room it has.
 */
export function useStickToEnd<T extends HTMLElement>(items: unknown, room?: unknown): RefObject<T | null> {
  const list = useRef<T>(null)
  const heightBefore = useRef(0)
  const roomBefore = useRef(0)
  useLayoutEffect(() => {
    const el = list.current
    if (!el) return
    // Compare with how it was before the change. Within 80 pixels counts as "at the end".
    const wasAtEnd = heightBefore.current - el.scrollTop - (roomBefore.current || el.clientHeight) < 80
    if (wasAtEnd) el.scrollTop = el.scrollHeight
    heightBefore.current = el.scrollHeight
    roomBefore.current = el.clientHeight
  }, [items, room])
  return list
}
