/**
 * The choice of the window's colours: as small dots in the top bar, and with names in Settings.
 */
import { motion } from 'motion/react'
import { useId } from 'react'
import type { Colours } from '../events'
import { Choice } from './controls'

const SETS: { value: Colours; name: string; about: string }[] = [
  { value: 'gulal', name: 'Gulal', about: 'Violet, pink and orange' },
  { value: 'peacock', name: 'Peacock', about: 'Blue, green and lime' },
  { value: 'moonlight', name: 'Moonlight', about: 'Pale blue and white' },
]

interface ColoursProps {
  value: Colours
  onChange: (value: Colours) => void
}

/** A round sample. `data-colours` gives it the colours of its own set, see style.css. */
function Sample({ of, className }: { of: Colours; className: string }) {
  return (
    <span
      aria-hidden
      data-colours={of}
      className={`${className} rounded-full bg-conic-210 from-grain-1 via-grain-3 to-grain-1 shadow-[inset_0_0_0_1px_rgb(255_255_255/0.2)]`}
    />
  )
}

/** The dots in the top bar of a large window. */
export function ColourDots({ value, onChange, disabled }: ColoursProps & { disabled: boolean }) {
  const group = useId()
  return (
    <fieldset disabled={disabled} className="hidden gap-0.5 roomy:flex">
      <legend className="sr-only">Colours</legend>
      {SETS.map(({ value: each, name }) => (
        <label
          key={each}
          title={name}
          className="relative grid size-9 cursor-pointer place-items-center rounded-full outline-ink has-focus-visible:outline-2 has-disabled:cursor-not-allowed has-disabled:opacity-50"
        >
          <input
            type="radio"
            name={group}
            aria-label={name}
            checked={each === value}
            onChange={() => onChange(each)}
            className="sr-only"
          />
          {each === value && (
            <motion.span
              layoutId="dot"
              transition={{ type: 'spring', stiffness: 260, damping: 26 }}
              className="absolute inset-0.75 rounded-full border-2 border-ink"
            />
          )}
          <Sample of={each} className="size-4.5" />
        </label>
      ))}
    </fieldset>
  )
}

/** The same choice in Settings, for windows of every size. */
export function ColourSettings({ value, onChange }: ColoursProps) {
  return (
    <fieldset>
      <legend className="text-2xl font-semibold compact:text-xl">Colours</legend>
      <div className="mt-3 grid grid-cols-3 gap-2 compact:grid-cols-1">
        {SETS.map(({ value: each, name, about }) => (
          <Choice key={each} group="colours" checked={each === value} onChoose={() => onChange(each)}>
            <Sample of={each} className="size-9 shrink-0" />
            <span className="min-w-0 flex-1 leading-snug">
              <span className="block font-medium">{name}</span>
              <span className="block text-sm text-quiet">{about}</span>
            </span>
          </Choice>
        ))}
      </div>
    </fieldset>
  )
}
