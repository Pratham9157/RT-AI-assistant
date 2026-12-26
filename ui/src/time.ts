/**
 * Turns the times of reminders into words, such as "Tomorrow, 15:00" and "every Monday".
 *
 * A time comes from the core as "2026-12-26T15:00:00", which means the clock of this PC.
 */
import { useEffect, useState } from 'react'
import type { Reminder } from './events'

const DAY = 86_400_000
const LATE = 5 * 60_000 // From here on, a reminder that rang counts as missed. In milliseconds.
const NEAR: Record<number, string> = { [-1]: 'Yesterday', 0: 'Today', 1: 'Tomorrow' }

/** Only the time of day: "15:00". The grains form it while a reminder rings. */
export function clockOf(at: string): string {
  return at.slice(11, 16)
}

/** The day and the time. A day that is not near gets its date, because "Monday" could be any Monday. */
export function whenOf(at: string, now: Date): string {
  const day = new Date(at)
  /** The start of a day, so that only the date counts. */
  const start = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  // Rounded, because a day has 23 or 25 hours when the clocks change.
  const near = NEAR[Math.round((start(day) - start(now)) / DAY)]
  const year = day.getFullYear() === now.getFullYear() ? undefined : 'numeric'
  const date = near ?? day.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year })
  return `${date}, ${clockOf(at)}`
}

/** Whether a reminder rang more than a few minutes ago, or rang late because RT was closed. */
export function isMissed({ at }: Reminder, now: Date): boolean {
  return now.getTime() - new Date(at).getTime() > LATE
}

/** The whole seconds until a moment, or 0 when it is over. Rounded up, so it shows 0 only when it is time. */
export function secondsTo(at: string, now: Date): number {
  return Math.max(0, Math.ceil((new Date(at).getTime() - now.getTime()) / 1000))
}

/** Whether a reminder rings within the hour, so that it is shown as a timer. */
export function isSoon({ at, rang }: Reminder, now: Date): boolean {
  return !rang && secondsTo(at, now) < 3600
}

/** How a reminder repeats, or '' if it rings once. */
export function repeatOf({ at, repeat }: Reminder): string {
  const weekday = new Date(at).toLocaleDateString('en-GB', { weekday: 'long' })
  return { never: '', daily: 'Every day', weekdays: 'Monday to Friday', weekly: `Every ${weekday}` }[repeat]
}

/** The time of day of something that happened, from its place on the performance.now() clock. */
export function clockAt(moment: number): string {
  return clockText(new Date(performance.timeOrigin + moment))
}

/** The hours and minutes of a moment, such as "09:05". */
export function clockText(date: Date): string {
  return [date.getHours(), date.getMinutes()].map((part) => String(part).padStart(2, '0')).join(':')
}

/** The seconds until a moment, counting down. */
export function useSecondsTo(at: string): number {
  const [left, setLeft] = useState(() => secondsTo(at, new Date()))
  useEffect(() => {
    /** Look at the clock again. A timer alone would be late more and more. */
    const look = () => setLeft(secondsTo(at, new Date()))
    look()
    const timer = setInterval(look, 200)
    return () => clearInterval(timer)
  }, [at])
  return left
}

/** The present time. It moves on by itself, so "Tomorrow" becomes "Today" while the window is open. */
export function useNow(every = 20_000): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), every)
    return () => clearInterval(timer)
  }, [every])
  return now
}
