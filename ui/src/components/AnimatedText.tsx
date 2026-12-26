/**
 * Text that moves when it changes: a state word, arriving sentences, and numbers.
 *
 * Adapted from "Text Scramble", "Text Effect" and "Sliding Number" of Motion Primitives, see
 * THIRD_PARTY.md. Changed so that they work without layout measuring, keep the joined letters of
 * Hindi and Gujarati together, and stand still when Windows is set to show no animations.
 */
import { motion, useReducedMotion, useSpring, useTransform, type MotionValue } from 'motion/react'
import { useEffect, useState } from 'react'

const SIGNS = 'ABCDEFGHKLMNPRSTUVWXYZabcdefghkmnopqrstuvwxyz'
const STEPS = 16

/** A short word in Latin letters. When it changes, random letters turn into the new word. */
export function Scramble({ text }: { text: string }) {
  const calm = useReducedMotion()
  const [step, setStep] = useState(STEPS)
  useEffect(() => {
    if (calm) return
    let done = 0
    setStep(0)
    // It ends after its last step and not after a fixed time, or a busy PC would keep the random letters.
    const timer = setInterval(() => {
      setStep(++done)
      if (done === STEPS) clearInterval(timer)
    }, 34)
    return () => clearInterval(timer)
  }, [text, calm])
  const ready = (step / STEPS) * text.length // Letters before this one are right already.
  const shown = [...text].map((letter, i) =>
    letter === ' ' || i < ready ? letter : SIGNS[Math.floor(Math.random() * SIGNS.length)],
  )
  return (
    <>
      <span className="sr-only">{text}</span>
      <span aria-hidden>{shown}</span>
    </>
  )
}

const LONG = 60 // From this many words on, only the whole text fades in. Many moving parts would be slow.

/** A sentence whose words come into focus one after another. Whole words, so joined letters stay joined. */
export function Arriving({ text }: { text: string }) {
  const parts = text.split(/(\s+)/)
  if (parts.length > LONG * 2) return text
  return parts.map((part, i) =>
    part.trim() === '' ? (
      part
    ) : (
      <motion.span
        key={i}
        initial={{ opacity: 0, y: 14, filter: 'blur(10px)' }}
        animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
        transition={{ duration: 0.45, delay: Math.min(i * 0.03, 1.5), ease: [0.2, 0.8, 0.2, 1] }}
        className="inline-block max-w-full"
      >
        {part}
      </motion.span>
    ),
  )
}

/** A whole number whose digits roll like those of a counter. Give screen readers the number elsewhere. */
export function Rolling({ value, digits = 1 }: { value: number; digits?: number }) {
  return (
    <span aria-hidden className="inline-flex leading-none tabular-nums">
      {[...String(value).padStart(digits, '0')].map((digit, i, all) => (
        // Counted from the right, so the ones stay the ones when the number gets longer.
        <Digit key={all.length - i} digit={Number(digit)} />
      ))}
    </span>
  )
}

/** One wheel of the counter, with the digits 0 to 9 on it. */
function Digit({ digit }: { digit: number }) {
  const calm = useReducedMotion()
  const wheel = useSpring(digit, { stiffness: 280, damping: 22, mass: 0.4 })
  useEffect(() => (calm ? wheel.jump(digit) : wheel.set(digit)), [wheel, digit, calm])
  return (
    <span className="relative inline-block overflow-y-clip">
      <span className="invisible">0</span>
      {Array.from({ length: 10 }, (_, face) => (
        <Face key={face} wheel={wheel} face={face} />
      ))}
    </span>
  )
}

/** One digit on the wheel. It is visible when the wheel has turned to it. */
function Face({ wheel, face }: { wheel: MotionValue<number>; face: number }) {
  const y = useTransform(wheel, (turned) => {
    const away = (((face - turned) % 10) + 10) % 10
    return `${away > 5 ? away - 10 : away}em`
  })
  return (
    <motion.span style={{ y }} className="absolute inset-0 text-center">
      {face}
    </motion.span>
  )
}
