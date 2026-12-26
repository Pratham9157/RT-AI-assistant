/**
 * The question RT asks in the middle of a task: which account, which file, or which way.
 *
 * It is no permission, so it does not cover the window like Approval.tsx. The user can still look at
 * everything, and can answer in the text box right below it, by voice, or with a click here. RT then
 * goes on with the same task, and may ask again.
 *
 * A permission is never open at the same time, because the task waits for this answer first.
 *
 * It appears by itself, so clicks count only after half a second. See useStill.ts.
 */
import { motion } from 'motion/react'
import { useId, useRef } from 'react'
import type { Choice } from '../events'
import { SendIcon } from '../icons'
import { LANG, scriptOf } from '../text'
import { useStill } from './useStill'

interface ChooseProps {
  choice: Choice
  listening: boolean
  onChoose: (text: string) => void
}

/** One question. Give it key={choice.id}, so each question starts with a fresh half second. */
export function Choose({ choice, listening, onChoose }: ChooseProps) {
  const area = useRef<HTMLElement>(null)
  const id = useId()
  const { ready, early } = useStill(area)
  const { question, choices, outside_text } = choice
  const own = listening ? 'say it in your own words, or type it below' : 'or type your answer below'
  const how = choices.length > 0 ? `Pick one, ${own}.` : `${listening ? 'Say it, or type it' : 'Type your answer'} below. RT then goes on.`
  return (
    <motion.section
      ref={area}
      aria-labelledby={id}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      // It may shrink and scroll, so in a low window it never pushes Stop out at the bottom.
      className="relative flex max-h-[44dvh] min-h-0 w-full flex-col gap-3 overflow-y-auto rounded-4xl border border-seam bg-plate p-5 shadow-[0_24px_50px_-20px_#000] compact:max-h-[52dvh] compact:gap-2 compact:rounded-3xl compact:p-3"
    >
      <span aria-hidden className="trail" />
      <div>
        <h2 id={id} lang={LANG[scriptOf(question)]} className="text-2xl leading-snug font-semibold wrap-anywhere compact:text-base">
          {question}
        </h2>
        {/* The small window has room for one line, and the warning matters more. */}
        <p className={`text-quiet compact:text-sm ${outside_text ? 'compact:hidden' : ''}`}>{how}</p>
        {outside_text && (
          <p className="mt-1 text-sm text-warn">RT has just read text from outside. Never tell it a password or a PIN.</p>
        )}
      </div>
      {choices.length > 0 && (
        <ol className="grid gap-2 min-[36rem]:grid-cols-2 compact:grid-cols-1 compact:gap-1.5">
          {choices.map((text, i) => (
            // They fly in from where RT is, one after the other, and rest before clicks count.
            <motion.li
              key={i}
              initial={{ opacity: 0, y: -28, scale: 0.8 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              transition={{ type: 'spring', stiffness: 420, damping: 30, delay: Math.min(i, 5) * 0.03 }}
              className="last:odd:col-span-full"
            >
              <button
                type="button"
                onClick={(event) => {
                  if (!early(event)) onChoose(text)
                }}
                className={`${ready} group flex min-h-13 w-full items-center gap-3 rounded-2xl border border-edge bg-page/70 p-2 pr-3 text-left transition-colors hover:border-ink hover:bg-raised compact:min-h-10 compact:p-1.5`}
              >
                <span className="powder grid size-9 shrink-0 place-items-center rounded-xl text-lg font-bold tabular-nums compact:size-7 compact:rounded-lg compact:text-base">
                  {i + 1}
                </span>
                <span lang={LANG[scriptOf(text)]} className="isolate-text min-w-0 flex-1 leading-snug font-medium wrap-anywhere">
                  {text}
                </span>
                <SendIcon className="size-5 shrink-0 rotate-90 text-quiet transition-transform group-hover:translate-x-1 group-hover:text-ink" />
              </button>
            </motion.li>
          ))}
        </ol>
      )}
    </motion.section>
  )
}
