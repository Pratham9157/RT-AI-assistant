/**
 * Everything that was said, as a thread of bubbles: the user on the right, RT on the left, and the time
 * beside each request. It opens out of the stage, see Conversation.tsx.
 */
import { motion } from 'motion/react'
import type { RtState } from '../events'
import type { ActionCard, Exchange } from '../state'
import { LANG, scriptOf } from '../text'
import { clockAt } from '../time'
import { Asked, Cannot, Mark } from './Bubbles'
import { Working } from './Working'

interface ThreadProps {
  exchanges: Exchange[]
  rt: RtState
  action: ActionCard | null
}

/** The list, the newest exchange at the end. */
export function Thread({ exchanges, rt, action }: ThreadProps) {
  return (
    <ol className="flex flex-col gap-7 pt-6 pb-3 compact:gap-4 compact:pt-3">
      {exchanges.map((each, i) => (
        <motion.li
          key={each.key}
          // The cards spread out from the bottom, where the pile was, the newest one first.
          initial={{ opacity: 0, y: 70, scale: 0.94 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          transition={{ type: 'spring', stiffness: 260, damping: 27, delay: Math.min(exchanges.length - 1 - i, 7) * 0.035 }}
          className="flex flex-col gap-3 compact:gap-2"
        >
          {each.asked && (
            <div className="flex items-center justify-end gap-3 pl-6 compact:gap-2 compact:pl-0">
              <time className="shrink-0 text-xs text-quiet tabular-nums">{clockAt(each.asked.at)}</time>
              <Asked line={each.asked} />
            </div>
          )}
          <div className="flex items-start gap-3 pr-6 compact:gap-2 compact:pr-0">
            <Mark />
            <div className="min-w-0 rounded-3xl rounded-tl-md border border-seam bg-raised/70 px-4.5 py-2.5 leading-relaxed compact:px-3 compact:py-1.5 compact:text-sm">
              {each.answer ? (
                <>
                  <span className="sr-only">RT: </span>
                  {each.answer.cannot && <Cannot />}
                  <p lang={LANG[scriptOf(each.answer.text)]} className="whitespace-pre-wrap wrap-anywhere">
                    {each.answer.text}
                  </p>
                </>
              ) : (
                // An older one without an answer was stopped, whatever RT is doing now.
                <Working rt={i === exchanges.length - 1 ? rt : 'idle'} action={action} small />
              )}
            </div>
          </div>
        </motion.li>
      ))}
    </ol>
  )
}
