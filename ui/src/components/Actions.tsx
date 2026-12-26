/**
 * What RT is doing and has done, the newest first, as a line of small steps.
 *
 * When an action is done, grains fly from RT to the part of the window that it changed. If it changed
 * nothing that can be seen here, they fly to this list.
 */
import { AnimatePresence, motion } from 'motion/react'
import { titleOf } from '../describe'
import { DeniedIcon, DoneIcon, EndedIcon, FailedIcon, Icon, RunningIcon } from '../icons'
import { drawingOf } from '../shapes'
import { STATUS_WORDS, type ActionCard } from '../state'
import { clockAt } from '../time'

/** Each status has its own icon and word, so colour is only an extra. */
const LOOKS = {
  running: { Icon: RunningIcon, tone: 'text-ink', disc: 'bg-ink text-page' },
  done: { Icon: DoneIcon, tone: 'text-good', disc: 'powder' },
  failed: { Icon: FailedIcon, tone: 'text-bad', disc: 'bg-bad text-page' },
  denied: { Icon: DeniedIcon, tone: 'text-warn', disc: 'bg-warn text-page' },
  ended: { Icon: EndedIcon, tone: 'text-quiet', disc: 'bg-raised text-quiet' },
} as const

const SPRING = { type: 'spring', stiffness: 260, damping: 26 } as const

/** The list of actions. */
export function Actions({ actions }: { actions: ActionCard[] }) {
  return (
    <section aria-labelledby="did" data-spot="did" className="flex min-h-40 flex-1 flex-col">
      <h2 id="did" className="pb-2 text-sm font-semibold text-quiet">
        What RT did
      </h2>
      {actions.length === 0 ? (
        <p className="text-quiet">Each step that RT takes on this PC appears here.</p>
      ) : (
        // tabIndex lets keyboard users scroll the list with the arrow keys.
        <div tabIndex={0} role="group" aria-labelledby="did" className="min-h-0 flex-1 overflow-y-auto rounded-2xl pr-1">
          <ul>
            <AnimatePresence initial={false}>
              {actions.toReversed().map((action, i) => (
                <Step key={action.id} action={action} newest={i === 0} />
              ))}
            </AnimatePresence>
          </ul>
        </div>
      )}
    </section>
  )
}

/** One action. The same step changes as its status changes. */
function Step({ action, newest }: { action: ActionCard; newest: boolean }) {
  const { tone, disc } = LOOKS[action.status]
  return (
    <motion.li
      layout="position"
      initial={{ opacity: 0, x: -28, filter: 'blur(8px)' }}
      animate={{ opacity: 1, x: 0, filter: 'blur(0px)' }}
      // A spring swings past its goal, and there is no blur below 0.
      transition={{ ...SPRING, filter: { duration: 0.25 } }}
      className="group relative flex gap-3 pb-3"
    >
      {/* The line that joins the steps. */}
      <span aria-hidden className="absolute top-9 bottom-0 left-4 w-px bg-seam group-last:hidden" />
      <span
        aria-hidden
        className={`grid size-8 shrink-0 place-items-center rounded-full transition-colors duration-500 ${
          newest || action.status !== 'done' ? disc : 'bg-raised text-quiet'
        }`}
      >
        <Icon name={drawingOf(action.tool, action.args)} className="size-4" />
      </span>
      <div className="min-w-0 flex-1 pt-1">
        <p className="leading-snug font-medium wrap-anywhere">{titleOf(action.tool, action.args)}</p>
        <p className={`flex items-center gap-1 text-sm ${tone}`}>
          <StatusMark status={action.status} />
          {STATUS_WORDS[action.status]}
          <time className="ml-auto text-quiet tabular-nums">{clockAt(action.at)}</time>
        </p>
        {/* A reason why something did not work must not hide behind "Details". */}
        {action.result && (newest || action.status !== 'done') && (
          <p className="line-clamp-2 text-sm wrap-anywhere text-quiet">{action.result}</p>
        )}
        <details className="text-sm text-quiet">
          <summary className="w-fit cursor-pointer rounded-md hover:text-ink">Details</summary>
          <pre className="mt-1 max-h-48 overflow-auto rounded-2xl bg-well p-3 font-exact text-xs whitespace-pre-wrap wrap-anywhere">
            {`${action.tool} ${JSON.stringify(action.args, null, 2)}`}
            {action.result && `\n\n${action.result}`}
          </pre>
        </details>
      </div>
    </motion.li>
  )
}

/** The status icon. It pops in again each time the status changes, to draw the eye. */
export function StatusMark({ status }: { status: ActionCard['status'] }) {
  const { Icon, tone } = LOOKS[status]
  return (
    <motion.span
      key={status}
      initial={{ scale: 0.4, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ type: 'spring', stiffness: 500, damping: 22 }}
      className={`shrink-0 ${tone}`}
    >
      <Icon className={`size-4 ${status === 'running' ? 'animate-spin' : ''}`} />
    </motion.span>
  )
}
