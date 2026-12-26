/**
 * The left side of the full window: the time, the next reminders, the routines and the notes.
 *
 * It only shows them and starts routines. They are changed by talking to RT, or in the Notebook.
 */
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { titleOf } from '../describe'
import type { Note, NotebookShown, PcShown, Reminder, Routine } from '../events'
import { DoneIcon, Icon, StopIcon } from '../icons'
import { drawingOf } from '../shapes'
import type { ActionCard } from '../state'
import { LANG, scriptOf } from '../text'
import { clockText, isSoon, repeatOf, useNow, whenOf } from '../time'
import { Rolling } from './AnimatedText'
import { Digits, Ring } from './Countdown'

const SPRING = { type: 'spring', stiffness: 260, damping: 26 } as const
const QUIET = 'flex items-center gap-1 rounded-md py-1 text-sm text-quiet hover:text-ink'

interface MyDayProps {
  notebook: NotebookShown | null
  routines: Routine[]
  pc: PcShown | null
  running: string | null // The name of the routine that RT is doing now.
  action: ActionCard | null // What RT does for it at this moment.
  connected: boolean
  onRun: (name: string) => void
  onStop: () => void
  onNotebook: () => void
}

/** All of it. */
export function MyDay({ notebook, routines, pc, running, action, connected, onRun, onStop, onNotebook }: MyDayProps) {
  const reminders = notebook?.reminders.filter((each) => !each.rang) ?? []
  return (
    <>
      <Clock pc={pc} />
      <section aria-labelledby="next-title">
        <h2 id="next-title" className="pb-2 text-sm font-semibold text-quiet">
          Reminders
        </h2>
        <div data-spot="reminders">
          {reminders.length > 0 ? (
            <Pile reminders={reminders} />
          ) : (
            <p className="text-quiet">
              None. Say <span lang="hi">“कल सुबह आठ बजे दवा याद दिलाना”</span>
            </p>
          )}
        </div>
      </section>
      {routines.length > 0 && (
        <section aria-labelledby="run-title">
          <h2 id="run-title" className="pb-2 text-sm font-semibold text-quiet">
            Routines
          </h2>
          <div className="flex flex-wrap gap-2">
            {routines.map(({ name }) => (
              <RoutineButton
                key={name}
                name={name}
                action={running === name ? action : null}
                running={running === name}
                disabled={!connected}
                onRun={() => onRun(name)}
                onStop={onStop}
              />
            ))}
          </div>
        </section>
      )}
      <Notes notes={notebook?.notes ?? []} disabled={!notebook} onNotebook={onNotebook} />
    </>
  )
}

/** The time in large digits, the date, and the battery. */
function Clock({ pc }: { pc: PcShown | null }) {
  const now = useNow(1000)
  return (
    <section aria-label="Clock">
      {/* Read as "15:04". Without the seconds, or a screen reader could never read it to the end. */}
      <time className="sr-only">{clockText(now)}</time>
      <div aria-hidden className="narrow flex items-baseline text-[5.5rem] leading-none font-semibold tracking-tighter low:text-7xl">
        <Rolling value={now.getHours()} digits={2} />
        <span className="mx-[0.03em] -translate-y-[0.06em] opacity-45">:</span>
        <Rolling value={now.getMinutes()} digits={2} />
        <span className="ml-2 text-2xl tracking-normal text-accent">
          <Rolling value={now.getSeconds()} digits={2} />
        </span>
      </div>
      <p className="mt-1 flex flex-wrap items-center gap-x-3 text-lg text-quiet">
        {now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}
        {pc?.battery != null && (
          <span className={`flex items-center gap-1.5 text-base ${pc.battery <= 20 && !pc.charging ? 'text-warn' : ''}`}>
            <Battery level={pc.battery} charging={pc.charging} />
            <span className="sr-only">Battery: </span>
            {pc.battery}%{pc.charging && <span className="sr-only">, charging</span>}
          </span>
        )}
      </p>
    </section>
  )
}

/** A battery that is as full as the real one. */
function Battery({ level, charging }: { level: number; charging: boolean }) {
  return (
    <svg viewBox="0 0 28 14" aria-hidden className="h-3.5 w-7" fill="none" stroke="currentColor" strokeWidth="1.5">
      <rect x="1" y="1" width="23" height="12" rx="3.5" />
      <path d="M26.5 5v4" strokeLinecap="round" />
      <rect x="3" y="3" width={(19 * level) / 100} height="8" rx="1.8" fill="currentColor" stroke="none" />
      {charging && <path d="M13.5 1.5 9.5 7.6h3l-1 4.9 4-6.1h-3Z" fill="var(--color-ink)" stroke="var(--color-page)" strokeWidth="1" />}
    </svg>
  )
}

const HEIGHT = 58 // Of one reminder, in pixels.
const IN_PILE = 4 // The Notebook shows the others.

/**
 * The next reminders, on top of each other like slips of paper. They spread out when opened, and a new
 * one drops onto the pile. One that rings within the hour is a timer, see Countdown.tsx. Adapted from "Card Stack" of Watermelon UI, see THIRD_PARTY.md.
 */
function Pile({ reminders }: { reminders: Reminder[] }) {
  const [open, setOpen] = useState(false)
  const now = useNow()
  const shown = reminders.slice(0, IN_PILE)
  const spread = open && shown.length > 1
  const height = spread ? shown.length * (HEIGHT + 8) - 8 : HEIGHT + Math.min(shown.length - 1, 2) * 9
  return (
    <>
      <motion.ul initial={false} animate={{ height }} transition={SPRING} className="relative">
        <AnimatePresence>
          {shown.map((each, i) => {
            const covered = !spread && i > 0
            const soon = isSoon(each, now)
            return (
              <motion.li
                key={each.id}
                aria-hidden={covered}
                initial={{ y: -46, opacity: 0, scale: 1.08, rotate: -4 }}
                animate={
                  spread
                    ? { y: i * (HEIGHT + 8), scale: 1, opacity: 1, rotate: 0 }
                    : { y: i * 9, scale: 1 - i * 0.05, opacity: i > 2 ? 0 : 1, rotate: 0 }
                }
                exit={{ opacity: 0, scale: 0.9 }}
                transition={SPRING}
                style={{ height: HEIGHT, zIndex: IN_PILE - i }}
                className="absolute inset-x-0 top-0 flex items-center gap-3 rounded-2xl border border-seam bg-plate pr-3 pl-2 shadow-[0_10px_24px_-10px_#000]"
              >
                <motion.span animate={{ opacity: covered ? 0 : 1 }} className="shrink-0">
                  {soon ? (
                    <Ring reminder={each} />
                  ) : (
                    <span className="powder grid size-10 place-items-center rounded-xl">
                      <Icon name="bell" className="size-4.5" />
                    </span>
                  )}
                </motion.span>
                <motion.span animate={{ opacity: covered ? 0 : 1 }} className="min-w-0 flex-1 leading-tight">
                  <span lang={LANG[scriptOf(each.text)]} title={each.text} className="block truncate font-medium">
                    {each.text}
                  </span>
                  <span className="block truncate text-sm text-quiet tabular-nums">
                    {[whenOf(each.at, now), repeatOf(each)].filter(Boolean).join(' · ')}
                  </span>
                </motion.span>
                {soon && !covered && <Digits reminder={each} />}
              </motion.li>
            )
          })}
        </AnimatePresence>
      </motion.ul>
      {shown.length > 1 && (
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className={`${QUIET} mt-1`}>
          {open ? 'Stack them' : reminders.length > IN_PILE ? `Show the next ${IN_PILE} of ${reminders.length}` : `Show all ${reminders.length}`}
          <motion.span animate={{ rotate: open ? 180 : 0 }}>
            <Icon name="more" className="size-4" />
          </motion.span>
        </button>
      )}
    </>
  )
}

const SHOW_DONE = 3000 // How long a finished routine says so, in milliseconds.
const CHANGE = {
  initial: { opacity: 0, scale: 0.8, filter: 'blur(5px)' },
  animate: { opacity: 1, scale: 1, filter: 'blur(0px)' },
  transition: { ...SPRING, filter: { duration: 0.25 } }, // A spring swings past its goal, and there is no blur below 0.
}

interface RoutineButtonProps {
  name: string
  running: boolean
  action: ActionCard | null
  disabled: boolean
  onRun: () => void
  onStop: () => void
}

/**
 * Starts a routine. While RT does it, the button shows the present step and can stop it. Adapted from
 * "Workflow Button" of Watermelon UI, see THIRD_PARTY.md.
 */
function RoutineButton({ name, running, action, disabled, onRun, onStop }: RoutineButtonProps) {
  const [done, setDone] = useState(false)
  const ran = useRef(false)
  useEffect(() => {
    if (running) {
      ran.current = true
      setDone(false)
      return
    }
    if (!ran.current) return
    ran.current = false
    setDone(true)
    const timer = setTimeout(() => setDone(false), SHOW_DONE)
    return () => clearTimeout(timer)
  }, [running])

  return (
    <motion.div
      layout
      transition={SPRING}
      style={{ borderRadius: 22 }} // Here and not as a class, because only then does it keep its form while growing.
      className={`relative max-w-full overflow-hidden border ${running ? 'border-ink bg-ink text-page' : 'border-seam bg-plate'}`}
    >
      <motion.div key={running ? `step ${action?.id}` : done ? 'done' : 'ready'} layout="position" {...CHANGE} className="flex h-10.5 items-center">
        {running ? (
          <>
            <span className="flex min-w-0 items-center gap-2 pl-3.5 font-medium">
              <Icon name={action ? drawingOf(action.tool, action.args) : 'running'} className={`size-4.5 shrink-0 ${action ? '' : 'animate-spin'}`} />
              <span className="truncate">{action ? titleOf(action.tool, action.args) : name}</span>
            </span>
            <button
              type="button"
              aria-label={`End ${name}`}
              title={`End ${name}`}
              data-stop // Always works at once, see App.tsx.
              onClick={onStop}
              className="m-1.5 grid size-7 shrink-0 place-items-center rounded-full bg-page/12 hover:bg-page/25"
            >
              <StopIcon className="size-4" />
            </button>
          </>
        ) : (
          <button
            type="button"
            disabled={disabled}
            aria-label={`Start ${name}`}
            onClick={onRun}
            className="flex h-full min-w-0 items-center gap-2 px-3.5 font-medium hover:bg-raised disabled:text-edge disabled:hover:bg-transparent"
          >
            {done ? <DoneIcon className="size-4.5 shrink-0 text-good" /> : <Icon name="bolt" className="size-4.5 shrink-0 text-accent" />}
            <span lang={LANG[scriptOf(name)]} className="truncate">
              {name}
            </span>
          </button>
        )}
      </motion.div>
      {running && <span aria-hidden className="flowing absolute inset-x-0 bottom-0 h-1" />}
    </motion.div>
  )
}

/** The newest notes, to read. */
function Notes({ notes, disabled, onNotebook }: { notes: Note[]; disabled: boolean; onNotebook: () => void }) {
  return (
    <section aria-labelledby="notes-title" data-spot="notes" className="flex min-h-0 flex-1 flex-col">
      <h2 id="notes-title" className="pb-1 text-sm font-semibold text-quiet">
        Notes
      </h2>
      {notes.length === 0 && <p className="text-quiet">Say “remember that…”, and it appears here.</p>}
      <ul className="overflow-hidden">
        <AnimatePresence initial={false}>
          {notes.toReversed().slice(0, 5).map((note) => (
            <motion.li
              key={note.id}
              layout="position"
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0 }}
              transition={SPRING}
              lang={LANG[scriptOf(note.text)]}
              className="border-b border-seam py-2 last:border-0"
            >
              <span className="line-clamp-2 leading-snug wrap-anywhere">{note.text}</span>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      <button type="button" disabled={disabled} onClick={onNotebook} className={`${QUIET} mt-auto w-fit pt-2 disabled:text-edge`}>
        Open the Notebook
        <Icon name="more" className="size-4 -rotate-90" />
      </button>
    </section>
  )
}
