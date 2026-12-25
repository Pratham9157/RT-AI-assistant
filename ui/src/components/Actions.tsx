/**
 * What RT is doing and has done, one card per action.
 *
 * A running card is where the orb's stream of letters lands, so the user sees real work happen.
 */
import { motion } from 'motion/react'
import { titleOf } from '../describe'
import { DeniedIcon, DoneIcon, EndedIcon, FailedIcon, RunningIcon } from '../icons'
import { STATUS_WORDS, type ActionCard } from '../state'
import { useStickToEnd } from './useStickToEnd'

/** Each status has its own icon and word, so colour is only an extra. */
const LOOKS = {
  running: { Icon: RunningIcon, tone: 'text-ivory' },
  done: { Icon: DoneIcon, tone: 'text-mint' },
  failed: { Icon: FailedIcon, tone: 'text-madder' },
  denied: { Icon: DeniedIcon, tone: 'text-saffron' },
  ended: { Icon: EndedIcon, tone: 'text-mist' },
} as const

/** The list of actions, newest at the bottom like the conversation. */
export function Actions({ actions }: { actions: ActionCard[] }) {
  const list = useStickToEnd<HTMLDivElement>(actions)
  return (
    <section aria-labelledby="did" className="flex min-h-0 flex-col justify-end">
      <h2 id="did" className="pb-2 text-sm font-medium text-mist">
        Actions
      </h2>
      {actions.length === 0 ? (
        <p className="text-mist">Each step RT takes on this PC appears here.</p>
      ) : (
        <div ref={list} data-action-list tabIndex={0} role="group" aria-labelledby="did" className="min-h-0 overflow-y-auto pr-2 fade-top">
          <ul className="flex flex-col gap-4 py-1">
            {actions.map((action) => (
              <Card key={action.id} action={action} />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

/** One action. The same card changes as its status changes. */
function Card({ action }: { action: ActionCard }) {
  const running = action.status === 'running'
  return (
    <motion.li
      initial={{ opacity: 0, x: 28 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ type: 'spring', stiffness: 260, damping: 28 }}
    >
      <div aria-hidden className={`h-px ${running ? 'flowing' : 'bg-seam'}`} />
      <div className="flex items-start gap-3 pt-3">
        <StatusMark status={action.status} />
        <div className="min-w-0 flex-1">
          <p className="wrap-anywhere text-lg leading-snug font-medium">{titleOf(action.tool, action.args)}</p>
          <p className={`text-sm ${LOOKS[action.status].tone}`}>{STATUS_WORDS[action.status]}</p>
          {action.result && <p className="mt-1 line-clamp-2 wrap-anywhere text-mist">{action.result}</p>}
          <Details action={action} />
        </div>
      </div>
    </motion.li>
  )
}

/** The status icon. It pops in again each time the status changes, to draw the eye. While the action
 *  runs, the orb looks for data-running and sends its letters here. */
export function StatusMark({ status }: { status: ActionCard['status'] }) {
  const { Icon, tone } = LOOKS[status]
  return (
    <motion.span
      key={status}
      data-running={status === 'running' || undefined}
      initial={{ scale: 0.4, opacity: 0 }}
      animate={{ scale: 1, opacity: 1 }}
      transition={{ type: 'spring', stiffness: 500, damping: 22 }}
      className={`mt-0.5 shrink-0 ${tone}`}
    >
      <Icon className={`size-5 ${status === 'running' ? 'animate-spin' : ''}`} />
    </motion.span>
  )
}

/** The exact action, arguments and full result, folded away until someone wants them. */
function Details({ action }: { action: ActionCard }) {
  return (
    <details className="mt-1 text-sm text-mist">
      <summary className="w-fit cursor-pointer rounded-sm py-0.5 hover:text-ivory">Details</summary>
      <pre className="mt-1 max-h-48 overflow-auto rounded-sm bg-deep p-3 font-exact text-xs whitespace-pre-wrap wrap-anywhere">
        {`${action.tool} ${JSON.stringify(action.args, null, 2)}`}
        {action.result && `\n\n${action.result}`}
      </pre>
    </details>
  )
}
