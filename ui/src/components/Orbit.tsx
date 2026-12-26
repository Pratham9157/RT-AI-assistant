/**
 * A sentence that slowly circles RT while it rests, and says how to call it.
 *
 * Adapted from "Spinning Text" of Motion Primitives, see THIRD_PARTY.md. It turns with CSS alone. It is
 * for the eye only: the microphone's button says the same to screen readers.
 */
export function Orbit({ word }: { word: string | undefined }) {
  // Without a wake word, only the shortcut and the button call RT.
  const sentence = word ? `say “${word}” and ask for anything` : 'press Ctrl + Win + R and ask for anything'
  const letters = [...`${sentence}   •   `.repeat(2)]
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 grid place-items-center [container-type:size]">
      <div className="circling size-0 text-sm font-medium text-quiet">
        {letters.map((letter, i) => (
          <span
            key={i}
            style={{ transform: `rotate(${(i / letters.length) * 360}deg)` }}
            className="absolute bottom-1/2 left-1/2 -ml-[0.5em] h-[min(46cqh,44cqw,17.5rem)] w-[1em] origin-bottom text-center whitespace-pre"
          >
            {letter}
          </span>
        ))}
      </div>
    </div>
  )
}
