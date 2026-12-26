/**
 * Things the user can ask, gliding past under RT. A click puts one into the text box, ready to change
 * or send.
 *
 * Adapted from "Infinite Slider" of Motion Primitives, see THIRD_PARTY.md. Written as a CSS animation,
 * so it costs nothing while it moves.
 */
import { useReducedMotion } from 'motion/react'
import { LANG, scriptOf } from '../text'

const EXAMPLES = [
  'ક્રોમ ખોલો',
  'आवाज़ थोड़ी कम करो',
  'Find my latest report',
  'કાલે સવારે આઠ વાગ્યે દવા લેવાનું યાદ કરાવજે',
  'Tidy up my Downloads folder',
  'यूट्यूब पर पुराने गाने चलाओ',
  'What is on my screen?',
  'મારી પાસે કેટલી બેટરી છે?',
]

/** The strip of examples. */
export function Examples({ onTry }: { onTry: (text: string) => void }) {
  const calm = useReducedMotion()
  // The second copy fills the gap that the first one leaves. It is only for the eye and the mouse.
  const copies = calm ? [false] : [false, true]
  return (
    <div
      role="group"
      aria-label="Examples"
      className={`w-full max-w-2xl shrink-0 py-1 low:hidden mask-x-from-88% mask-x-to-100% ${calm ? 'overflow-x-auto px-8' : 'overflow-x-clip'}`}
    >
      <div className={`flex w-max ${calm ? '' : 'gliding'}`}>
        {copies.map((copy) => (
          <ul key={String(copy)} aria-hidden={copy} className="flex gap-2 pr-2">
            {EXAMPLES.map((text) => (
              <li key={text}>
                <button
                  type="button"
                  tabIndex={copy ? -1 : undefined}
                  lang={LANG[scriptOf(text)]}
                  onClick={() => onTry(text)}
                  className="h-9.5 rounded-full border border-seam bg-plate/90 px-4 whitespace-nowrap hover:border-ink hover:bg-ink hover:text-page"
                >
                  {text}
                </button>
              </li>
            ))}
          </ul>
        ))}
      </div>
    </div>
  )
}
