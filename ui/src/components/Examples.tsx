/**
 * Things the user can ask. A click puts one into the text box, ready to change or send.
 *
 * Before anything was said, they glide past under RT. Later they stand still on the stage, behind the button
 * "Ideas". See Conversation.tsx.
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

interface ExamplesProps {
  gliding?: boolean // In one row that moves. Otherwise all of them stand still, one beside the other.
  onTry: (text: string) => void
}

/** The examples as buttons. */
export function Examples({ gliding = false, onTry }: ExamplesProps) {
  const calm = useReducedMotion()
  if (!gliding || calm) {
    return <List onTry={onTry} className={`flex-wrap ${gliding ? 'max-w-2xl justify-center low:hidden' : ''}`} />
  }
  return (
    // They come out of the dark and dissolve in it. A short fade would look as if they were cut off.
    <div className="w-full max-w-2xl shrink-0 overflow-x-clip py-1 mask-x-from-60% mask-x-to-98% low:hidden">
      <div className="gliding flex w-max">
        <List onTry={onTry} className="pr-2" />
        {/* The second copy fills the gap that the first one leaves. It is only for the eye and the mouse. */}
        <List onTry={onTry} className="pr-2" copy />
      </div>
    </div>
  )
}

/** All examples once. */
function List({ onTry, className, copy }: { onTry: (text: string) => void; className: string; copy?: boolean }) {
  return (
    <ul aria-label="Examples" aria-hidden={copy} className={`flex gap-2 ${className}`}>
      {EXAMPLES.map((text) => (
        <li key={text}>
          <button
            type="button"
            tabIndex={copy ? -1 : undefined}
            lang={LANG[scriptOf(text)]}
            onClick={() => onTry(text)}
            className="min-h-9.5 rounded-full border border-seam bg-plate/90 px-4 text-left transition-colors hover:border-ink hover:bg-ink hover:text-page compact:min-h-8 compact:px-3 compact:text-sm"
          >
            {text}
          </button>
        </li>
      ))}
    </ul>
  )
}
