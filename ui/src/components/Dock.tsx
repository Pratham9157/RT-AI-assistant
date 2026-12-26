/**
 * The row of buttons under the text box, for things that need no AI. Buttons near the mouse grow.
 *
 * Adapted from "Dock" of Motion Primitives, see THIRD_PARTY.md. Changed so that every item is a real
 * button, and that the dock keeps its height, so nothing else on the page moves.
 */
import { AnimatePresence, motion, useMotionValue, useReducedMotion, useSpring, useTransform, type MotionValue } from 'motion/react'
import { useRef, useState } from 'react'
import type { HandTool } from '../events'
import { Icon } from '../icons'
import type { Drawing } from '../shapes'

/** One button: its name, its drawing, and the action it starts. */
interface Item {
  name: string
  drawing: Drawing
  tool: HandTool
  args: Record<string, string>
}

const ITEMS: Item[] = [
  { name: 'Browser', drawing: 'globe', tool: 'open_website', args: { url: 'https://www.google.com' } },
  { name: 'YouTube', drawing: 'video', tool: 'open_website', args: { url: 'https://www.youtube.com' } },
  { name: 'Files', drawing: 'folder', tool: 'open_app', args: { name: 'File Explorer' } },
  { name: 'Calculator', drawing: 'calculator', tool: 'open_app', args: { name: 'Calculator' } },
  { name: 'Screenshot', drawing: 'camera', tool: 'take_screenshot', args: {} },
  { name: 'Lock the PC', drawing: 'lock', tool: 'lock_pc', args: {} },
]

const SIZE = 44 // Of a button at rest, in pixels.
const GROWN = 70 // Directly under the mouse.
const NEAR = 110 // From this distance on, a button grows.

interface DockProps {
  disabled: boolean
  onUse: (item: Item) => void
}

/** The dock. */
export function Dock({ disabled, onUse }: DockProps) {
  const mouse = useMotionValue(Infinity) // Where it is, from the left of the window.
  return (
    <div
      role="group"
      aria-label="Open something"
      onMouseMove={(event) => mouse.set(event.clientX)}
      onMouseLeave={() => mouse.set(Infinity)}
      className="mx-auto flex h-15 w-fit items-end gap-2.5 rounded-3xl border border-seam bg-plate/90 px-3 pb-2 low:hidden"
    >
      {ITEMS.map((item) => (
        <DockButton key={item.name} item={item} mouse={mouse} disabled={disabled} onUse={() => onUse(item)} />
      ))}
    </div>
  )
}

interface DockButtonProps {
  item: Item
  mouse: MotionValue<number>
  disabled: boolean
  onUse: () => void
}

/** One button, with its name above it while the mouse or the keyboard is on it. */
function DockButton({ item, mouse, disabled, onUse }: DockButtonProps) {
  const button = useRef<HTMLButtonElement>(null)
  const calm = useReducedMotion()
  const [named, setNamed] = useState(false)
  const wanted = useTransform(mouse, (x) => {
    if (calm || !button.current || x === Infinity) return SIZE
    const box = button.current.getBoundingClientRect()
    return SIZE + (GROWN - SIZE) * Math.max(0, 1 - Math.abs(x - box.x - box.width / 2) / NEAR)
  })
  const size = useSpring(wanted, { mass: 0.1, stiffness: 150, damping: 12 })
  return (
    <motion.button
      ref={button}
      type="button"
      aria-label={item.name}
      disabled={disabled}
      onClick={onUse}
      onPointerEnter={() => setNamed(true)}
      onPointerLeave={() => setNamed(false)}
      onFocus={(event) => setNamed(event.currentTarget.matches(':focus-visible'))}
      onBlur={() => setNamed(false)}
      whileTap={{ scale: 0.9 }}
      style={{ width: size, height: size }}
      className="group relative grid shrink-0 place-items-center rounded-[26%] bg-raised text-ink disabled:text-edge"
    >
      <span aria-hidden className="powder absolute inset-0 rounded-[inherit] opacity-0 transition-opacity duration-200 group-hover:opacity-100 group-disabled:hidden" />
      <Icon name={item.drawing} className="relative size-1/2 group-hover:text-on-powder group-disabled:text-edge" />
      <AnimatePresence>
        {named && (
          <motion.span
            aria-hidden
            initial={{ opacity: 0, y: 4, x: '-50%' }}
            animate={{ opacity: 1, y: 0, x: '-50%' }}
            exit={{ opacity: 0, y: 4, x: '-50%' }}
            transition={{ duration: 0.15 }}
            className="pointer-events-none absolute -top-9 left-1/2 rounded-lg bg-ink px-2.5 py-1 text-sm font-semibold whitespace-nowrap text-page"
          >
            {item.name}
          </motion.span>
        )}
      </AnimatePresence>
    </motion.button>
  )
}
