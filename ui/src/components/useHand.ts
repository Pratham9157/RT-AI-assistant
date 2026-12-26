/**
 * Lets the user turn a dial that belongs to the PC.
 *
 * While the hand moves, the dial shows the hand and not the PC, whose answer is always a little late.
 * The PC gets a new value at most every 80 milliseconds, and always the last one.
 */
import { useEffect, useRef, useState } from 'react'

const PAUSE = 80 // Between two messages, in milliseconds. Setting the volume takes about 30.
export const TRUST = 1500 // How long the hand is believed when the PC does not confirm, in milliseconds.

/** `real` is the value of the PC. Returns the value to show, and a function for a new one. */
export function useHand(real: number, send: (value: number) => void): [number, (value: number) => void] {
  const [hand, setHand] = useState<number | null>(null)
  const newest = useRef(real)
  const waiting = useRef<ReturnType<typeof setTimeout>>(undefined)

  // Show the real value again once the PC has it, or if it does not follow.
  useEffect(() => {
    if (hand === null) return
    const timer = setTimeout(() => setHand(null), hand === real ? PAUSE * 2 : TRUST)
    return () => clearTimeout(timer)
  }, [hand, real])
  useEffect(() => () => clearTimeout(waiting.current), [])

  /** Send a value, and after a pause whatever is newer by then. */
  function tell(value: number): void {
    send(value)
    waiting.current = setTimeout(() => {
      waiting.current = undefined
      if (newest.current !== value) tell(newest.current)
    }, PAUSE)
  }

  /** Take a new value from the user. */
  function turn(value: number): void {
    const next = Math.min(100, Math.max(0, Math.round(value)))
    if (next === (hand ?? real)) return
    setHand(next)
    newest.current = next
    if (!waiting.current) tell(next)
  }
  return [hand ?? real, turn]
}
