/** Keeps a list scrolled to its newest item, unless the user scrolled up to read something. */
import { useLayoutEffect, useRef, type RefObject } from 'react'

/** Attach the returned ref to a scrolling element. `items` is whatever the list shows. */
export function useStickToEnd<T extends HTMLElement>(items: unknown): RefObject<T | null> {
  const list = useRef<T>(null)
  const heightBefore = useRef(0)
  useLayoutEffect(() => {
    const el = list.current
    if (!el) return
    // Compare with the height before the new item arrived. Within 80 pixels counts as "at the end".
    const wasAtEnd = heightBefore.current - el.scrollTop - el.clientHeight < 80
    if (wasAtEnd) el.scrollTop = el.scrollHeight
    heightBefore.current = el.scrollHeight
  }, [items])
  return list
}
