/**
 * Ignores clicks that were meant for something else.
 *
 * Why: questions and reminders appear by themselves, while the user may be about to click. So a click
 * counts only after the buttons have been on the screen, in the same place, for half a second.
 */
import { useLayoutEffect, useRef, useState, type MouseEvent, type RefObject } from 'react'

/** How long clicks are ignored after the buttons appear or move, in milliseconds. */
export const GUARD = 500

/**
 * Watch the place of `area`. `shown` names what is in it: when that changes, the wait starts again,
 * even if the place stays the same.
 */
export function useStill(area: RefObject<HTMLElement | null>, shown = '') {
  const since = useRef(Infinity) // Infinity means "not on screen here yet", so no click counts.
  const [still, setStill] = useState(false) // The same for the eye: the buttons are faint at first.

  // Start the half second only when the buttons have really been drawn, and again each time they
  // move, for example because the window was resized. A hidden window draws nothing, so a click made
  // while bringing it back cannot count either.
  useLayoutEffect(() => {
    let before = ''
    since.current = Infinity
    setStill(false)
    let frame = requestAnimationFrame(function look() {
      const { x, y, width, height } = area.current!.getBoundingClientRect()
      const place = [x, y, width, height].join()
      if (place !== before) {
        since.current = Infinity // The new place is drawn only after this function.
        setStill(false)
      } else if (since.current === Infinity) {
        since.current = performance.now()
        setStill(true)
      }
      before = place
      frame = requestAnimationFrame(look)
    })
    return () => cancelAnimationFrame(frame)
  }, [shown])

  return {
    /** The style of the buttons, which shows that clicks do not count yet. */
    ready: still ? 'arming' : 'opacity-25',
    /** True for a click that came too early. */
    // timeStamp is when the user clicked. The current time could be later if the PC is busy.
    early: (event: Pick<MouseEvent, 'timeStamp'>) => event.timeStamp - since.current < GUARD,
  }
}
