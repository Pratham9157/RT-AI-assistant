/**
 * The parts of the window that say how RT is: its state in words, the AI that is answering, the
 * connection, and problems.
 */
import { useEffect, useState, type ReactNode } from 'react'
import { titleOf } from '../describe'
import type { Provider } from '../events'
import { AlertIcon, FailedIcon } from '../icons'
import type { Look } from '../orb/engine'
import type { Announcement, Connection, Problem, WindowState } from '../state'

/** The state in one or two words. The orb shows the same thing with shape and movement. */
const LABELS: Record<Look, string> = {
  idle: 'Ready',
  listening: 'Listening',
  thinking: 'Thinking',
  acting: 'Working',
  asking: 'Needs your answer',
  speaking: 'Speaking',
  ringing: 'Reminder',
  offline: 'Disconnected',
}

/** One short line that adds what the label alone does not say. */
export function detailOf(look: Look, state: WindowState): string {
  if (look === 'listening') return 'The microphone is on.'
  if (look === 'offline') return state.connection === 'connecting' ? '' : 'RT cannot hear you or act.'
  const running = state.actions.findLast((action) => action.status === 'running')
  return look === 'acting' && running ? titleOf(running.tool, running.args) : ''
}

/** The label under the orb. */
export function StateLabel({ look, state }: { look: Look; state: WindowState }) {
  return (
    <div className="text-center">
      <p data-state={look} className="wide text-3xl leading-tight font-semibold compact:text-lg">
        {state.connection === 'connecting' ? 'Connecting' : LABELS[look]}
      </p>
      {/* A small window shows this in its own line instead, see Newest in App.tsx. The space stays
          when there is no detail, so the orb does not jump up and down. */}
      <p className="mx-auto min-h-6 max-w-md truncate text-mist compact:hidden">{detailOf(look, state)}</p>
    </div>
  )
}

/** Which AI is answering, and why RT switched if it did. A small window has room for fewer words. */
export function ProviderNote({ provider, compact }: { provider: Provider | null; compact: boolean }) {
  if (!provider) return null
  return (
    // A small window has no room for the note, so it becomes a tooltip there.
    <div title={provider.note || undefined} className="min-w-0 text-right compact:truncate compact:text-xs">
      <p className="text-balance compact:truncate">
        <span className="text-mist">{compact ? 'AI:' : 'Answered by'}</span> <span className="font-medium">{provider.name}</span>
      </p>
      {provider.note && <p className="text-sm text-mist compact:hidden">{provider.note}</p>}
    </div>
  )
}

interface ConnectionNoticeProps {
  connection: Connection
  retryAt: number | null
  onRetry: () => void
}

/** Says that the core is gone and what happens next. */
export function ConnectionNotice({ connection, retryAt, onRetry }: ConnectionNoticeProps) {
  const [, redraw] = useState(0)
  // Update the countdown while waiting for the next attempt.
  useEffect(() => {
    if (retryAt === null) return
    const timer = setInterval(() => redraw((n) => n + 1), 500)
    return () => clearInterval(timer)
  }, [retryAt])

  if (connection === 'refused') {
    // The secret changes each time RT starts, so only a new window can work.
    return <Notice>This window can no longer connect. Close it and open RT again.</Notice>
  }
  if (connection !== 'lost') return null
  // retryAt is null while an attempt is being made.
  const seconds = retryAt === null ? 0 : Math.ceil((retryAt - performance.now()) / 1000)
  return (
    <Notice>
      <span className="flex-1 tabular-nums">
        RT is not running or stopped answering. {seconds > 0 ? `Trying again in ${seconds} s.` : 'Trying again now.'}
      </span>
      <button type="button" onClick={onRetry} className="shrink-0 rounded-sm px-2 py-1 font-medium underline underline-offset-4 hover:text-white">
        Try now
      </button>
    </Notice>
  )
}

/** Problems reported by the core. They stay until closed, so none is missed. */
export function Problems({ problems, onDismiss }: { problems: Problem[]; onDismiss: (key: number) => void }) {
  return (
    // The alert region is always present, because screen readers only announce changes inside it.
    <div role="alert" className="flex flex-col gap-2 compact:max-h-20 compact:overflow-y-auto">
      {problems.map((problem) => (
        <Notice key={problem.key}>
          <span className="max-h-24 flex-1 overflow-y-auto wrap-anywhere">{problem.text}</span>
          <button
            type="button"
            onClick={() => onDismiss(problem.key)}
            aria-label={`Close this message: ${problem.text}`}
            className="grid size-7 shrink-0 place-items-center rounded-sm hover:bg-madder/20"
          >
            <FailedIcon className="size-4" />
          </button>
        </Notice>
      ))}
    </div>
  )
}

/** The shared look of a problem: an icon, words and a border. */
function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="flex items-center gap-3 rounded-md border border-madder/70 bg-deep px-3 py-2 text-ivory compact:gap-2 compact:px-2 compact:py-1 compact:text-sm">
      <AlertIcon className="size-5 shrink-0 text-madder" />
      {children}
    </div>
  )
}

/**
 * Text only for screen readers: replies, finished actions, reminders, and when the microphone turns on.
 *
 * An open dialog hides everything outside it from screen readers, so App.tsx puts this inside the
 * topmost one. What was there before it moved has been read already, and is left out.
 */
export function Announcer({ announcements, langOf }: { announcements: Announcement[]; langOf: (text: string) => string }) {
  const [read] = useState(announcements.at(-1)?.key ?? 0)
  return (
    <div role="log" aria-live="polite" className="sr-only">
      {announcements.filter((item) => item.key > read).map((item) => (
        <p key={item.key} lang={langOf(item.text)}>
          {item.text}
        </p>
      ))}
    </div>
  )
}
