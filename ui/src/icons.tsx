/**
 * The icons used in the window, drawn for this project as simple lines on a 24 by 24 grid.
 *
 * All are hidden from screen readers, because there is always a text label next to them.
 */
import type { ReactNode } from 'react'

/** The shared frame: size, line thickness and colour taken from the surrounding text. */
function icon(shape: ReactNode) {
  return function Icon({ className = 'size-5' }: { className?: string }) {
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
        {shape}
      </svg>
    )
  }
}

export const MicIcon = icon(<path d="M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" />)
export const StopIcon = icon(<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor" />)
export const SendIcon = icon(<path d="M12 19V5M6 11l6-6 6 6" />)
export const DoneIcon = icon(<path d="m5 12.5 4.5 4.5L19 7.5" />)
export const FailedIcon = icon(<path d="m7 7 10 10M17 7 7 17" />)
export const DeniedIcon = icon(<path d="M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16ZM6.5 6.5l11 11" />)
export const EndedIcon = icon(<path d="M6 12h12" />)
export const RunningIcon = icon(<path d="M12 4a8 8 0 1 1-8 8" />)
export const AlertIcon = icon(<path d="M12 4 3 19.5h18L12 4ZM12 10v4.5M12 17v.1" />)
export const SmallerIcon = icon(<path d="M20 10h-6V4M14 10l6.5-6.5M4 14h6v6M10 14l-6.5 6.5" />)
export const LargerIcon = icon(<path d="M14 4h6v6M20 4l-6.5 6.5M10 20H4v-6M4 20l6.5-6.5" />)
export const BellIcon = icon(<path d="M12 3.5v1M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 1.5H5ZM10 20.5h4" />)
export const NotebookIcon = icon(<path d="M7 3.5h10.5a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7ZM4.5 8H7M4.5 12H7M4.5 16H7M11 8.5h4.5M11 12h4.5" />)
export const SettingsIcon = icon(
  <path d="M10.3 5.6L10.5 2.9L13.5 2.9L13.7 5.6L15.3 6.3L17.3 4.5L19.5 6.7L17.7 8.7L18.4 10.3L21.1 10.5L21.1 13.5L18.4 13.7L17.7 15.3L19.5 17.3L17.3 19.5L15.3 17.7L13.7 18.4L13.5 21.1L10.5 21.1L10.3 18.4L8.7 17.7L6.7 19.5L4.5 17.3L6.3 15.3L5.6 13.7L2.9 13.5L2.9 10.5L5.6 10.3L6.3 8.7L4.5 6.7L6.7 4.5L8.7 6.3ZM12 9.4a2.6 2.6 0 1 0 0 5.2 2.6 2.6 0 0 0 0-5.2Z" />,
)
