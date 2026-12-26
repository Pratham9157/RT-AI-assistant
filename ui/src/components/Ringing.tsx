/**
 * The reminders that rang, until the user puts them away.
 *
 * Losing one by accident must be hard, because the window comes forward by itself when a reminder
 * rings, and the user may be clicking or typing at that moment:
 *
 * - They never take the keyboard focus.
 * - Their buttons are at the top right. Stop, the microphone and the text box are at the bottom, and
 *   the "Yes" of a question is on the left.
 * - Clicks count only after the buttons have been still for half a second. See useStill.ts.
 */
import { motion } from 'motion/react'
import { useId, useRef, type MouseEvent, type RefObject } from 'react'
import type { ClientMessage, Reminder } from '../events'
import { BellIcon, DoneIcon } from '../icons'
import { LANG, scriptOf } from '../text'
import { clockOf, isMissed, useNow, whenOf } from '../time'
import { useStill } from './useStill'

interface RingingProps {
  reminders: Reminder[] // At least one, the oldest first.
  compact: boolean // A small window has room for one at a time.
  covered: boolean // True while a question is on top. Afterwards the half second starts again.
  connected: boolean
  rest: RefObject<HTMLElement | null> // Gets the focus after the last reminder was put away.
  send: (message: ClientMessage) => boolean
}

/** The panel with all of them. App.tsx shows it only while something rings. */
export function Ringing({ reminders, compact, covered, connected, rest, send }: RingingProps) {
  const area = useRef<HTMLElement>(null)
  const now = useNow()
  const { ready, early } = useStill(area, `${reminders.map((each) => each.id + each.at)} ${covered}`)
  const shown = compact ? reminders.slice(0, 1) : reminders

  /** Tell the core what the user chose. The reminder disappears when the core has really done it. */
  function choose(event: MouseEvent, message: ClientMessage): void {
    if (early(event) || !send(message)) return
    // The clicked button disappears, and the focus must not go with it.
    ;(reminders.length > 1 ? area : rest).current?.focus()
  }

  return (
    <motion.section
      ref={area}
      tabIndex={-1}
      aria-label="Reminders that rang"
      initial={{ opacity: 0, y: -20 }}
      animate={{ opacity: covered ? 0.1 : 1, y: 0 }} // It steps back behind a question.
      transition={{ type: 'spring', stiffness: 260, damping: 24 }}
      // It may shrink and scroll, so in a very low window it never pushes Stop out at the bottom.
      className="mx-auto max-h-[40dvh] min-h-0 [@media(max-height:639px)]:max-h-[28dvh] flex w-full max-w-2xl flex-col rounded-3xl glass compact:mt-1 compact:max-h-none!"
    >
      <ul className="reading fade-ends min-h-0 divide-y divide-seam overflow-y-auto rounded-[inherit]">
        {shown.map((each) => (
          <Rang
            key={each.id}
            reminder={each}
            missed={isMissed(each, now)}
            when={isMissed(each, now) ? whenOf(each.at, now) : clockOf(each.at)}
            compact={compact}
            more={reminders.length - shown.length}
            ready={ready}
            disabled={!connected}
            onDone={(event) => choose(event, { type: 'remove_reminder', id: each.id })}
            onLater={(event) => choose(event, { type: 'snooze_reminder', id: each.id })}
          />
        ))}
      </ul>
    </motion.section>
  )
}

interface RangProps {
  reminder: Reminder
  missed: boolean
  when: string
  compact: boolean
  more: number // How many are not shown here.
  ready: string
  disabled: boolean
  onDone: (event: MouseEvent) => void
  onLater: (event: MouseEvent) => void
}

const CHOICE =
  'flex min-h-10 items-center gap-2 rounded-full border px-4 font-semibold compact:min-h-8 compact:px-3 compact:text-sm ' +
  'disabled:border-seam disabled:bg-transparent disabled:text-edge'

/** One reminder: its words, its time, and the two choices. */
function Rang({ reminder, missed, when, compact, more, ready, disabled, onDone, onLater }: RangProps) {
  const id = useId() // Tells a screen reader which reminder a button belongs to.
  return (
    <li className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 px-4 py-3 compact:px-3 compact:py-2">
      {/* A long text gets the whole width, and its buttons a line of their own. */}
      <div className={`flex min-w-0 flex-1 items-start gap-3 compact:gap-2 ${reminder.text.length > 90 ? 'basis-full' : 'basis-64'}`}>
        {/* It swings once, like a bell that was just struck. */}
        <motion.span
          animate={{ rotate: [0, -22, 18, -12, 7, 0] }}
          transition={{ duration: 1, delay: 0.15 }}
          className="powder grid size-11 shrink-0 origin-top place-items-center rounded-2xl compact:size-8 compact:rounded-xl"
        >
          <BellIcon className="size-6 compact:size-4.5" />
        </motion.span>
        <div className="min-w-0 flex-1">
          <p
            id={id}
            lang={LANG[scriptOf(reminder.text)]}
            // In a small window a long text scrolls, also with the arrow keys. It shows three lines, or
            // two in the lowest windows.
            tabIndex={compact ? 0 : undefined}
            className="text-xl leading-snug font-medium wrap-anywhere compact:max-h-17 compact:overflow-y-auto compact:text-base compact:[@media(max-height:359px)]:max-h-12"
          >
            {reminder.text}
          </p>
          <p className="flex flex-wrap gap-x-2 text-quiet tabular-nums compact:text-sm">
            {missed && <span className="font-semibold text-ink">Missed</span>}
            {when}
          </p>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-2 compact:w-full">
        <p className="flex-1 text-sm text-quiet">{more > 0 && `${more} more`}</p>
        <button
          type="button"
          disabled={disabled}
          aria-describedby={id}
          onClick={onLater}
          className={`${CHOICE} ${ready} border-edge hover:bg-raised`}
        >
          In 10 minutes
        </button>
        <button
          type="button"
          disabled={disabled}
          aria-describedby={id}
          onClick={onDone}
          className={`${CHOICE} ${ready} border-ink bg-ink text-page hover:bg-white`}
        >
          <DoneIcon className="size-4" />
          Done
        </button>
      </div>
    </li>
  )
}
