/**
 * The buttons, text fields and switches of the Settings screen, so all of them look and work alike.
 */
import { useId } from 'react'

/** An ordinary button. `aria-disabled` looks disabled but keeps the keyboard focus. */
export const BUTTON =
  'min-h-9 shrink-0 rounded-md border border-thread px-3 font-medium hover:bg-raised ' +
  'disabled:border-seam disabled:text-thread disabled:hover:bg-transparent ' +
  'aria-disabled:cursor-not-allowed aria-disabled:border-seam aria-disabled:text-thread aria-disabled:hover:bg-transparent'

/** A text field. */
export const FIELD = 'min-h-9 min-w-0 flex-1 rounded-md border border-thread bg-deep px-3 disabled:border-seam read-only:text-mist'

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
        <p id={`${id}-about`} className="text-sm text-mist">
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
