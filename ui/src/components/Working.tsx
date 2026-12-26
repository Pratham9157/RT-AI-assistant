/**
 * What RT does until its answer comes, in the place where the answer will stand. So the user sees at once
 * that RT has understood that it is its turn.
 *
 * The light that runs through the words is adapted from "Text Shimmer" of Motion Primitives, see THIRD_PARTY.md.
 */
import { motion } from 'motion/react'
import { titleOf } from '../describe'
import type { RtState } from '../events'
import { Icon } from '../icons'
import { drawingOf } from '../shapes'
import type { ActionCard } from '../state'

/** Widths like those of real words, for the lights in the place of the answer. */
const WORDS = ['4rem', '6.5rem', '2.5rem', '5rem', '3rem', '6rem', '3.5rem', '5.5rem', '2.5rem', '4.5rem']

interface WorkingProps {
  rt: RtState
  action: ActionCard | null // The newest action of the present request.
  small?: boolean // In the thread, where the other answers are small too.
}

/** A picture and words for the present step, and lights where the words of the answer will be. */
export function Working({ rt, action, small = false }: WorkingProps) {
  if (rt === 'idle') {
    // RT was stopped, or decided that the words were not meant for it. Late, because RT begins to think a
    // moment after the words appear, and this must not flash up before that.
    return (
      <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1 }} className={`text-quiet ${small ? '' : 'pt-3 pb-1 text-xl'}`}>
        No answer.
      </motion.p>
    )
  }
  const acting = rt === 'acting' && action
  const words = acting ? titleOf(action.tool, action.args) : rt === 'asking' ? 'Waiting for your answer' : 'Thinking'
  return (
    <div className={small ? '' : 'pt-4 pb-1 compact:pt-2'}>
      <motion.div
        key={acting ? action.id : words}
        initial={{ opacity: 0, x: -16 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ type: 'spring', stiffness: 300, damping: 26 }}
        className={`flex items-center ${small ? 'gap-2.5' : 'gap-4 compact:gap-2.5'}`}
      >
        <span aria-hidden className={`thinking-ring grid shrink-0 place-items-center rounded-full ${small ? 'size-8' : 'size-14 compact:size-9'}`}>
          {acting && <Icon name={drawingOf(action.tool, action.args)} className={small ? 'size-4' : 'size-6 compact:size-4.5'} />}
        </span>
        <p className={`shimmer line-clamp-2 min-w-0 leading-snug font-semibold wrap-anywhere ${small ? '' : 'text-3xl low:text-2xl compact:text-lg'}`}>{words}</p>
      </motion.div>
      {!small && (
        <div aria-hidden className="coming mt-5 mb-2 compact:mt-3 compact:mb-1">
          {WORDS.map((width, i) => (
            <i key={i} style={{ width }} />
          ))}
        </div>
      )}
    </div>
  )
}
