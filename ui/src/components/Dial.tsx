/**
 * The volume dial and the brightness slider.
 *
 * Adapted from "Rotary Knob" and "Brightness Slider" of Watermelon UI, see THIRD_PARTY.md. Changed so
 * that turning is relative, like a real knob: a careless click on it cannot make the PC loud at once.
 */
import { motion } from 'motion/react'
import { useEffect, useRef, type KeyboardEvent, type PointerEvent } from 'react'
import { Icon } from '../icons'
import { Rolling } from './AnimatedText'

const TICKS = 60
const SWEEP = 288 // How far the dial turns from 0 to 100, in degrees.
const START = -SWEEP / 2 // 0 is at the lower left.
const MIDDLE = 0.08 // So close to the middle, a tiny movement is a large turn. Part of the width.

/** What the arrow keys and their neighbours do, as on every slider. */
const KEYS: Record<string, (value: number) => number> = {
  ArrowUp: (value) => value + 2,
  ArrowRight: (value) => value + 2,
  ArrowDown: (value) => value - 2,
  ArrowLeft: (value) => value - 2,
  PageUp: (value) => value + 10,
  PageDown: (value) => value - 10,
  Home: () => 0,
  End: () => 100,
}

interface DialProps {
  value: number
  muted: boolean
  disabled: boolean
  onTurn: (value: number) => void
}

/** The dial. It turns with the mouse, the wheel or the keys, and by itself when RT changes the volume. */
export function Dial({ value, muted, disabled, onTurn }: DialProps) {
  const dial = useRef<HTMLDivElement>(null)
  const grip = useRef<{ angle: number; value: number } | null>(null) // While the user holds it.
  // The wheel's listener lives longer than one drawing of the page, so it reads the newest from here.
  const now = useRef({ value, onTurn, disabled })
  now.current = { value, onTurn, disabled }

  // React's own wheel events cannot stop the column behind the dial from scrolling along.
  useEffect(() => {
    const element = dial.current!
    const wheel = (event: WheelEvent) => {
      const { value, onTurn, disabled } = now.current
      if (disabled || event.deltaY === 0) return
      event.preventDefault()
      onTurn(value + (event.deltaY < 0 ? 2 : -2))
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [])

  /** Where the pointer is: its angle, with 0 at the top, and how far from the middle. */
  function pointerAt(event: PointerEvent): { angle: number; far: number } {
    const box = dial.current!.getBoundingClientRect()
    const x = event.clientX - box.x - box.width / 2
    const y = event.clientY - box.y - box.height / 2
    return { angle: (Math.atan2(x, -y) * 180) / Math.PI, far: Math.hypot(x, y) / box.width }
  }

  /** Take hold of the dial. This alone changes nothing. */
  function hold(event: PointerEvent): void {
    if (disabled || event.button !== 0) return
    dial.current!.setPointerCapture(event.pointerId)
    grip.current = { angle: pointerAt(event).angle, value }
  }

  /** Turn it as far as the hand turned. */
  function move(event: PointerEvent): void {
    if (!grip.current) return
    const { angle, far } = pointerAt(event)
    let turned = far < MIDDLE ? 0 : angle - grip.current.angle
    turned -= Math.round(turned / 360) * 360 // The short way round, also past the bottom.
    const next = Math.min(100, Math.max(0, grip.current.value + (turned / SWEEP) * 100))
    grip.current = { angle, value: next }
    if (turned) onTurn(next)
  }

  /** Turn it with the keyboard. */
  function key(event: KeyboardEvent): void {
    const change = KEYS[event.key]
    if (!change || disabled) return
    event.preventDefault()
    onTurn(change(value))
  }

  return (
    <div
      ref={dial}
      role="slider"
      tabIndex={disabled ? -1 : 0}
      aria-label="Volume"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
      aria-valuetext={`${value}%${muted ? ', muted' : ''}`}
      aria-disabled={disabled}
      onPointerDown={hold}
      onPointerMove={move}
      onPointerUp={() => (grip.current = null)}
      onPointerCancel={() => (grip.current = null)}
      onKeyDown={key}
      className="relative mx-auto size-48 cursor-grab touch-none rounded-full select-none active:cursor-grabbing aria-disabled:cursor-not-allowed aria-disabled:opacity-50 low:size-36"
    >
      <svg viewBox="0 0 100 100" aria-hidden className="absolute inset-0 overflow-visible">
        {Array.from({ length: TICKS + 1 }, (_, i) => {
          const part = i / TICKS
          const on = !muted && value > 0 && part * 100 <= value
          return (
            <line
              key={i}
              x1="50"
              x2="50"
              y1={on ? 1.6 : 3.4}
              y2="8.6"
              transform={`rotate(${START + part * SWEEP} 50 50)`}
              strokeWidth={on ? 1.5 : 0.8}
              strokeLinecap="round"
              // From RT's coolest colour at 0 to a warm one at 100.
              stroke={on ? `color-mix(in oklab, var(--color-grain-3) ${part * 100}%, var(--color-grain-1))` : 'var(--color-edge)'}
              strokeOpacity={on ? 1 : 0.5}
            />
          )
        })}
      </svg>
      <motion.div
        className="knob absolute inset-[15%] rounded-full"
        initial={false}
        animate={{ rotate: START + (value / 100) * SWEEP }}
        transition={{ type: 'spring', stiffness: 220, damping: 21 }}
      >
        <span className="absolute top-[4.5%] left-1/2 h-[12%] w-1.25 -translate-x-1/2 rounded-full bg-grain-4 shadow-[0_0_12px_var(--color-grain-3)]" />
      </motion.div>
      <div className="knob-face pointer-events-none absolute inset-[28%] grid place-items-center rounded-full font-bold">
        {muted ? <span className="text-lg low:text-sm">Muted</span> : <span className="text-4xl low:text-3xl"><Rolling value={value} /></span>}
      </div>
    </div>
  )
}

interface LightProps {
  value: number
  disabled: boolean
  onTurn: (value: number) => void
}

/** The brightness of the screen: a real slider with a drawing on top, so keys and screen readers just work. */
export function Light({ value, disabled, onTurn }: LightProps) {
  return (
    <div className="relative h-11 overflow-hidden rounded-full border border-seam bg-plate has-focus-visible:outline-2 has-focus-visible:outline-offset-3 has-focus-visible:outline-ink has-disabled:opacity-50">
      <span aria-hidden className="absolute inset-x-6 inset-y-0 flex items-center justify-between">
        {Array.from({ length: 6 }, (_, i) => (
          <span key={i} className="size-1.25 rounded-full bg-edge/60" />
        ))}
      </span>
      <motion.span
        aria-hidden
        initial={false}
        animate={{ width: `calc(${value / 100} * (100% - 2.625rem) + 2.625rem)` }}
        transition={{ type: 'spring', stiffness: 300, damping: 30 }}
        className="powder-line absolute inset-y-0 left-0 flex justify-end rounded-full"
      >
        <span className="m-0.75 grid aspect-square place-items-center rounded-full bg-ink text-page">
          <Icon name="sun" className="size-4.5" />
        </span>
      </motion.span>
      <input
        type="range"
        min={0}
        max={100}
        value={value}
        disabled={disabled}
        aria-label="Screen brightness"
        onChange={(event) => onTurn(event.target.valueAsNumber)}
        className="absolute inset-0 h-full w-full cursor-ew-resize opacity-0 disabled:cursor-not-allowed"
      />
    </div>
  )
}
