/**
 * What was said, by the user and by RT. The newest words are large, under RT, as if RT speaks them.
 * Older ones are smaller and can be scrolled back to.
 *
 * It is plain text on purpose: replies can contain words from web pages, so nothing here becomes a
 * link or formatting.
 */
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useState } from 'react'
import { DeniedIcon } from '../icons'
import type { Line } from '../state'
import { LANG, scriptOf } from '../text'
import { Arriving } from './AnimatedText'
import { useStickToEnd } from './useStickToEnd'

/** The conversation, or a greeting when nothing has been said yet. `room` changes when it gets more or less room. */
export function Conversation({ lines, room }: { lines: Line[]; room: unknown }) {
  const list = useStickToEnd<HTMLDivElement>(lines, room)
  return (
    <section aria-labelledby="said" className="h-[clamp(6.5rem,27%,15rem)] w-full shrink-0">
      <h2 id="said" className="sr-only">
        Conversation
      </h2>
      {lines.length === 0 ? (
        <Greeting />
      ) : (
        // tabIndex lets keyboard users scroll the list with the arrow keys.
        <div ref={list} tabIndex={0} aria-labelledby="said" role="group" className="h-full overflow-y-auto rounded-3xl px-2 fade-top">
          <ul className="flex min-h-full flex-col justify-center gap-2 py-1 text-center text-balance">
            {lines.map((line, i) => (
              <Said key={line.key} line={line} newest={i === lines.length - 1} />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

/** Short words are shown large. A long answer needs smaller letters to stay readable. */
function sizeOf({ text, role }: Line, newest: boolean): string {
  if (!newest) return role === 'rt' ? 'text-lg' : 'text-base text-quiet'
  if (role === 'user') return 'text-2xl font-medium'
  return text.length <= 80 ? 'text-3xl leading-snug font-semibold low:text-2xl' : text.length <= 200 ? 'text-2xl font-medium low:text-xl' : 'text-lg'
}

/** One line. */
function Said({ line, newest }: { line: Line; newest: boolean }) {
  const script = scriptOf(line.text)
  return (
    <motion.li initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3 }}>
      {/* The size says who speaks. In words it is only for screen readers. */}
      <span className="sr-only">{line.role === 'rt' ? 'RT' : 'You'}</span>
      {/* With an icon and words, so that it never depends on colour. */}
      {line.cannot && (
        <span className="mx-auto flex w-fit items-center gap-1.5 rounded-full border border-warn/50 bg-page/70 px-3 py-0.5 text-sm font-medium text-warn">
          <DeniedIcon className="size-4" />
          Cannot do this
        </span>
      )}
      {/* `lang` makes screen readers use a Hindi or Gujarati voice. Their letters need more height. */}
      <p lang={LANG[script]} className={`mx-auto max-w-160 whitespace-pre-wrap wrap-anywhere ${sizeOf(line, newest)}`}>
        {newest ? <Arriving text={line.text} /> : line.text}
      </p>
    </motion.li>
  )
}

const GREETINGS = ['What shall we do?', 'क्या करना है?', 'શું કરવું છે?']

/** Shown at first use. The greeting changes from language to language, so users see that RT knows theirs. */
function Greeting() {
  const calm = useReducedMotion()
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    if (calm) return
    const timer = setInterval(() => setTurn((old) => (old + 1) % GREETINGS.length), 3600)
    return () => clearInterval(timer)
  }, [calm])
  const text = GREETINGS[turn]!
  return (
    <div className="grid h-full place-items-center text-center text-4xl font-semibold low:text-3xl">
      <p className="sr-only">Ask in Hindi, Gujarati or English.</p>
      <AnimatePresence mode="wait" initial={false}>
        <motion.p
          key={text}
          aria-hidden
          lang={LANG[scriptOf(text)]}
          exit={{ opacity: 0, y: -16, filter: 'blur(8px)' }}
          transition={{ duration: 0.3 }}
        >
          <Arriving text={text} />
        </motion.p>
      </AnimatePresence>
    </div>
  )
}
