/**
 * The buttons, text fields, switches, choices and cards of the Settings screen and the Notebook, so all
 * of them look and work alike.
 */
import { useId, type ReactNode } from 'react'
import { DoneIcon } from '../icons'

/** An ordinary button. `aria-disabled` looks disabled but keeps the keyboard focus. */
export const BUTTON =
  'min-h-10 shrink-0 rounded-full border border-edge bg-plate px-4 font-medium transition-transform hover:bg-raised active:scale-95 ' +
  'disabled:border-seam disabled:text-edge disabled:hover:bg-plate ' +
  'aria-disabled:cursor-not-allowed aria-disabled:border-seam aria-disabled:text-edge aria-disabled:hover:bg-plate'

/** A text field. */
export const FIELD = 'min-h-10 min-w-0 flex-1 rounded-2xl border border-edge bg-well px-3.5 disabled:border-seam read-only:text-quiet'

/** A group of things that belong together. */
export const CARD = 'rounded-4xl border border-seam bg-plate/80 p-6 compact:rounded-3xl compact:p-4'

interface SwitchProps {
  label: string
  about: string // What the switch does, in a sentence or two.
  on: boolean
  disabled?: boolean
  onChange: (on: boolean) => void
}

/** An on/off setting. It says "On" or "Off" in words, so it does not depend on colour. */
export function Switch({ label, about, on, disabled, onChange }: SwitchProps) {
  const id = useId()
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <label htmlFor={id} className="text-lg font-medium compact:text-base">
          {label}
        </label>
        <p id={`${id}-about`} className="text-sm text-quiet">
          {about}
        </p>
      </div>
      {/* Hidden from screen readers, because they already say whether a switch is on. */}
      <span aria-hidden className="w-6 pt-0.5 text-right">
        {on ? 'On' : 'Off'}
      </span>
      <input
        id={id}
        type="checkbox"
        role="switch"
        checked={on}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        aria-describedby={`${id}-about`}
        className="switch mt-0.5"
      />
    </div>
  )
}

interface ChoiceProps {
  group: string // The same for all options that belong together, so the arrow keys move between them.
  checked: boolean
  onChoose: () => void
  children: ReactNode
}

/** One option of several. A tick marks the chosen one, so it does not depend on colour. */
export function Choice({ group, checked, onChoose, children }: ChoiceProps) {
  return (
    <label className="group relative flex cursor-pointer items-center gap-3 rounded-2xl border border-edge bg-page/60 px-3.5 py-2.5 outline-offset-3 outline-ink transition-colors not-has-disabled:hover:bg-raised has-checked:border-ink has-checked:bg-raised has-focus-visible:outline-2 has-disabled:cursor-not-allowed has-disabled:opacity-60 compact:gap-2 compact:px-2.5">
      <input type="radio" name={group} checked={checked} onChange={onChoose} className="sr-only" />
      {children}
      <DoneIcon className="invisible size-5 shrink-0 group-has-checked:visible compact:absolute compact:top-1 compact:right-1 compact:size-4" />
    </label>
  )
}
