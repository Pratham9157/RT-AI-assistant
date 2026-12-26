/**
 * What was said, by the user and by RT, in all three scripts.
 *
 * It is plain text on purpose: replies can contain words from web pages, so nothing here becomes a
 * link or formatting.
 */
import { motion } from 'motion/react'
import { DeniedIcon } from '../icons'
import type { Line } from '../state'
import { LANG, scriptOf, type Script } from '../text'
import { useStickToEnd } from './useStickToEnd'

/** The small ink mark before each line. It matches the letters in the orb. */
const INK: Record<Script, string> = { deva: 'bg-saffron', gujr: 'bg-mint', latn: 'bg-ivory' }

interface ConversationProps {
  lines: Line[]
  onTry: (text: string) => void // Puts an example into the text box.
}

/** The conversation, or some examples when nothing has been said yet. */
export function Conversation({ lines, onTry }: ConversationProps) {
  const list = useStickToEnd<HTMLDivElement>(lines)
  return (
    <section aria-labelledby="said" className="flex min-h-0 flex-col justify-end">
      <h2 id="said" className="pb-2 text-sm font-medium text-mist">
        Conversation
      </h2>
      {lines.length === 0 ? (
        <Examples onTry={onTry} />
      ) : (
        // tabIndex lets keyboard users scroll the list with the arrow keys.
        <div ref={list} tabIndex={0} aria-labelledby="said" role="group" className="min-h-0 overflow-y-auto pr-2 fade-top">
          <ul className="flex flex-col gap-5 py-1">
            {lines.map((line) => (
              <Said key={line.key} line={line} />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

/** One line. RT's lines are larger, because the reply is what the user is waiting for. */
function Said({ line }: { line: Line }) {
  const script = scriptOf(line.text)
  const fromRt = line.role === 'rt'
  return (
    <motion.li initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }}>
      <p className="flex items-center gap-2 text-sm text-mist">
        <span aria-hidden className={`h-0.5 w-4 ${INK[script]}`} />
        {fromRt ? 'RT' : 'You'}
        {/* With an icon and words, so that it never depends on colour. */}
        {line.cannot && (
          <span className="flex items-center gap-1 text-saffron">
            <DeniedIcon className="size-4" />
            Cannot do this
          </span>
        )}
      </p>
      {/* `lang` makes screen readers use a Hindi or Gujarati voice. */}
      <p
        lang={LANG[script]}
        className={`whitespace-pre-wrap wrap-anywhere ${fromRt ? 'text-lg leading-relaxed' : 'text-base leading-relaxed text-mist'}`}
      >
        {line.text}
      </p>
    </motion.li>
  )
}

const EXAMPLES = ['ક્રોમ ખોલો', 'आवाज़ थोड़ी कम करो', 'Find my latest report']

/** Shown at first use, so an empty window explains what to do. */
function Examples({ onTry }: { onTry: (text: string) => void }) {
  return (
    <div className="min-h-0 overflow-y-auto">
      <p className="text-lg">Ask in Hindi, Gujarati or English. For example:</p>
      <ul className="mt-3 flex flex-col items-start gap-2">
        {EXAMPLES.map((text) => (
          <li key={text}>
            <button
              type="button"
              lang={LANG[scriptOf(text)]}
              onClick={() => onTry(text)}
              className="flex items-center gap-3 rounded-sm py-1 text-lg text-mist hover:text-ivory"
            >
              <span aria-hidden className={`h-0.5 w-4 ${INK[scriptOf(text)]}`} />
              {text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
