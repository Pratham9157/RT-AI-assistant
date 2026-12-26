/**
 * A reminder that rings within the hour, shown as a timer: a ring that empties, and rolling digits.
 *
 * The words beside it still say the time of day. Screen readers get only that, because a voice that counts
 * every second would hide everything else.
 */
import type { Reminder } from '../events'
import { BellIcon } from '../icons'
import { useSecondsTo } from '../time'
import { Rolling } from './AnimatedText'

// How many seconds each reminder still had when this window first saw it. The core does not send when it was
// made, and with this the ring of a new timer is full at first, whether it takes ten seconds or half an hour.
const began = new Map<string, number>()

/** How much of its time is left, from 1 to 0. */
function partOf({ id, at }: Reminder, left: number): number {
  const key = `${id} ${at}`
  if (!began.has(key)) began.set(key, left)
  return Math.min(1, left / Math.max(1, began.get(key)!))
}

/** The ring around the bell. */
export function Ring({ reminder }: { reminder: Reminder }) {
  const left = useSecondsTo(reminder.at)
  return (
    <span aria-hidden className={`relative grid size-10 shrink-0 place-items-center ${left <= 10 ? 'text-warn' : 'text-accent'}`}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90" fill="none" strokeWidth="3.5" strokeLinecap="round">
        <circle cx="20" cy="20" r="17.5" className="stroke-seam" />
        <circle
          cx="20"
          cy="20"
          r="17.5"
          pathLength="1"
          stroke="currentColor"
          strokeDasharray="1 1"
          strokeDashoffset={1 - partOf(reminder, left)}
          className={`transition-[stroke-dashoffset] duration-1000 ease-linear ${left === 0 ? 'opacity-0' : ''}`}
        />
      </svg>
      <BellIcon className="size-4.5" />
    </span>
  )
}

/** The time that is left, such as 4:07. */
export function Digits({ reminder }: { reminder: Reminder }) {
  const left = useSecondsTo(reminder.at)
  return (
    <span aria-hidden className={`narrow flex shrink-0 items-baseline text-[1.7rem] leading-none font-semibold ${left <= 10 ? 'text-warn' : 'text-ink'}`}>
      <Rolling value={Math.floor(left / 60)} />
      <span className="mx-px -translate-y-[0.06em] opacity-60">:</span>
      <Rolling value={left % 60} digits={2} />
    </span>
  )
}
