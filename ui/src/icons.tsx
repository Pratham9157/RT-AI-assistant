/**
 * The icons used in the window. The drawings themselves are in shapes.ts.
 *
 * All are hidden from screen readers, because there is always a text label next to them.
 */
import type { ReactNode } from 'react'
import { DRAWINGS, type Drawing } from './shapes'

interface IconProps {
  className?: string
}

/** The shared frame: size, line thickness and colour taken from the surrounding text. */
function Frame({ className = 'size-5', children }: IconProps & { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {children}
    </svg>
  )
}

/** Any drawing by its name, for lists where the name comes from an action. */
export function Icon({ name, className }: IconProps & { name: Drawing }) {
  return (
    <Frame className={className}>
      <path d={DRAWINGS[name]} />
    </Frame>
  )
}

/** Make a component for one drawing. */
const icon = (name: Drawing) => (props: IconProps) => <Icon name={name} {...props} />

export const MicIcon = icon('mic')
export const SendIcon = icon('send')
export const DoneIcon = icon('check')
export const FailedIcon = icon('cross')
export const DeniedIcon = icon('no')
export const EndedIcon = icon('dash')
export const RunningIcon = icon('running')
export const AlertIcon = icon('alert')
export const SmallerIcon = icon('smaller')
export const LargerIcon = icon('larger')
export const BellIcon = icon('bell')
export const NotebookIcon = icon('book')
export const SettingsIcon = icon('gear')
export const TalkIcon = icon('talk')
export const HearIcon = icon('hear')
export const KeyboardIcon = icon('keyboard')

/** A filled square. It is the only filled icon, so Stop is found at once. */
export function StopIcon(props: IconProps) {
  return (
    <Frame {...props}>
      <rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor" />
    </Frame>
  )
}
