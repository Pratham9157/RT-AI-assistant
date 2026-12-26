/**
 * The bar of an open conversation, from "RT on" to "RT off". It is there for as long as RT hears
 * everything, because that must always be visible.
 *
 * Its lines move with the real loudness. App.tsx writes that straight into --level many times a second,
 * without drawing the page again.
 */
import { AnimatePresence, motion } from 'motion/react'
import type { RefObject } from 'react'

interface TalkProps {
  on: boolean
  choosing: boolean // True while RT asks how to go on. A very low window then has no room for this bar.
  word?: string | undefined // The wake word that ends it, if there is one.
  connected: boolean
  wave: RefObject<HTMLSpanElement | null>
  onEnd: () => void
}

const LINES = Array.from({ length: 13 }, (_, i) => i)

/** The bar above the text box. It opens and closes, and Stop below it never moves. */
export function Talk({ on, choosing, word, connected, wave, onEnd }: TalkProps) {
  return (
    <AnimatePresence initial={false}>
      {on && (
        <motion.section
          aria-label="Open conversation"
          initial={{ opacity: 0, scale: 0.6, y: 24 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.7, y: 24 }}
          transition={{ type: 'spring', stiffness: 320, damping: 24 }}
          className={`powder-line relative mx-auto w-fit max-w-full shrink-0 rounded-full p-0.5 shadow-[0_0_36px_-8px_var(--color-grain-2)] ${choosing ? '[@media(max-height:320px)]:hidden' : ''}`}
        >
          <div className="flex items-center gap-4 rounded-full bg-page/92 py-1.5 pr-1.5 pl-5 compact:gap-2.5 compact:py-1 compact:pr-1 compact:pl-3.5">
            <span ref={wave} aria-hidden className="wave">
              {LINES.map((line) => (
                <i key={line} />
              ))}
            </span>
            <p className="min-w-0 leading-tight compact:text-sm">
              <span className="font-semibold">Just talk.</span>{' '}
              {word && <span className="text-quiet compact:hidden">Say “{word} off” when you are done.</span>}
            </p>
            <button
              type="button"
              onClick={onEnd}
              disabled={!connected}
              className="min-h-9 shrink-0 rounded-full bg-ink px-4 font-semibold text-page transition-transform hover:bg-white active:scale-95 disabled:opacity-50 compact:min-h-7 compact:px-3 compact:text-sm"
            >
              End
            </button>
          </div>
        </motion.section>
      )}
    </AnimatePresence>
  )
}
