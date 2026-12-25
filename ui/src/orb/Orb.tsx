/**
 * Puts the orb on the page and decides which words it spells, and when.
 *
 * The canvas covers the whole window behind everything else, so letters can fly from the orb to an
 * action card. Screen readers skip it: the label under the orb says the same thing in words.
 */
import { useEffect, useRef, useState, type RefObject } from 'react'
import type { Line } from '../state'
import { phrasesOf } from '../text'
import { createOrb, type Look, type Places } from './engine'
import { FONT } from './glyphs'

export type OrbHandle = NonNullable<ReturnType<typeof createOrb>>

/** Find the space reserved for the orb, and the mark on the running action's card. */
function measure(): Places {
  // An open approval has its own space, which comes later in the page and so wins. A hidden space
  // has no width and does not count.
  const slot = [...document.querySelectorAll('[data-orb-slot]')].findLast((el) => el.clientWidth > 0)
  const list = document.querySelector('[data-action-list]')?.getBoundingClientRect()
  const mark = [...document.querySelectorAll('[data-running]')].at(-1)?.getBoundingClientRect() ?? null
  // Ignore a card that has been scrolled out of its list.
  const visible = mark && (!list || (mark.bottom > list.top && mark.top < list.bottom))
  return { slot: slot?.getBoundingClientRect() ?? new DOMRect(0, 0, innerWidth, innerHeight), target: visible ? mark : null }
}

/** How long to show a phrase: time for the letters to gather, plus about the speed of speech. */
function timeFor(phrase: string): number {
  return 1300 + phrase.length * 60
}

/**
 * Choose the phrase to spell right now.
 *
 * What the user said is shown when it arrives. A reply is shown phrase by phrase while RT speaks.
 * shortcut: the timing is estimated, because the core does not say which word is being spoken.
 * Upgrade if rt/events.py ever gains word timings.
 */
function usePhrase(look: Look, line: Line | undefined): string {
  const [phrase, setPhrase] = useState('')
  const seen = useRef(0) // The key of the newest line already handled.
  const spoken = useRef(0) // The key of the newest line that RT has said aloud.
  const key = line?.key
  // RT also speaks when a reminder rings. Then it does not say the newest line again.
  const voicing = look === 'speaking' && line?.role === 'rt' && line.key !== spoken.current
  useEffect(() => {
    if (!line) return
    // RT stopped speaking, so its words must not start again from the beginning.
    if (seen.current === line.key && !voicing) return setPhrase('')
    seen.current = line.key
    const phrases = phrasesOf(line.text)
    // RT's reply can arrive before its voice is ready. Until then, show only the first phrase.
    const total = line.role === 'user' || voicing ? phrases.length : 1
    let next = 0
    let timer: ReturnType<typeof setTimeout>
    /** Show the next phrase, or clear the orb after the last one. */
    const step = () => {
      const current = next < total ? phrases[next]! : ''
      setPhrase(current)
      next++
      if (current) timer = setTimeout(step, timeFor(current))
    }
    step()
    return () => {
      clearTimeout(timer)
      if (voicing) spoken.current = line.key
    }
    // `line` itself is left out: its key already says when it is a different line.
  }, [key, voicing])
  return phrase
}

interface OrbProps {
  look: Look
  line: Line | undefined // The newest line of conversation.
  word: string | undefined // Spelled instead of the conversation, while a wake word is recorded.
  time: string | undefined // Of the reminder that rang, if there is one.
  layout: string // Changes whenever something appears that moves the orb, so a still orb can redraw.
  handle: RefObject<OrbHandle | null> // Gives the app a direct way to report loudness.
}

/** The orb's canvas. */
export function Orb({ look, line, word, time = '', layout, handle }: OrbProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [ready, setReady] = useState<'loading' | 'yes' | 'no'>('loading')
  const said = usePhrase(look, line)
  // A reminder shows its time, like a clock, also while RT says it aloud. Everything new comes first.
  const phrase = word ?? (said || (look === 'ringing' || look === 'speaking' ? time : ''))

  // Start the orb once its fonts are loaded. Otherwise the letters would be drawn in a wrong font.
  useEffect(() => {
    let stopped = false
    const motion = matchMedia('(prefers-reduced-motion: reduce)')
    /** Follow the Windows animation setting, also when it changes while RT is open. */
    const follow = () => handle.current?.setCalm(motion.matches)
    void Promise.all(['A', 'अ', 'અ'].map((letter) => document.fonts.load(`700 40px ${FONT}`, letter))).then(() => {
      if (stopped || !canvas.current) return
      handle.current = createOrb(canvas.current, measure)
      setReady(handle.current ? 'yes' : 'no')
      follow()
      motion.addEventListener('change', follow)
    })
    return () => {
      stopped = true
      motion.removeEventListener('change', follow)
      handle.current?.destroy()
      handle.current = null
    }
  }, [handle])

  useEffect(() => handle.current?.show(look, phrase), [look, phrase, ready, handle])
  useEffect(() => handle.current?.refresh(), [layout, handle])

  return (
    <>
      <canvas ref={canvas} aria-hidden className="pointer-events-none fixed inset-0 h-full w-full" />
      {/* Without WebGL there is no orb, so show the same idea as still text. */}
      {ready === 'no' && (
        <p aria-hidden className="pointer-events-none fixed inset-x-0 top-1/4 text-center text-6xl">
          <span className="text-saffron">अ</span> <span className="text-mint">અ</span> A
        </p>
      )}
    </>
  )
}
