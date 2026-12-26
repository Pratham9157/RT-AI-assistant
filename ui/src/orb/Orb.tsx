/**
 * Puts RT's animation on the page, and tells it what to form and where grains fly.
 *
 * The canvas covers the whole window behind everything else, so grains can fly from RT to any part of
 * it. Screen readers skip it: the words on the page say the same thing.
 */
import { useEffect, useRef, useState, type RefObject } from 'react'
import { spotOf, type Shape } from '../shapes'
import type { ActionCard, Line } from '../state'
import { createOrb, type Find, type Look } from './engine'
import { FONT } from './points'

export type OrbHandle = NonNullable<ReturnType<typeof createOrb>>

/** Find the space reserved for RT. */
const slot: Find = () =>
  // An open approval has its own space, which comes later in the page and so wins. A hidden space has
  // no width and does not count.
  [...document.querySelectorAll('[data-orb-slot]')].findLast((each) => each.clientWidth > 0)

/** Find a part of the window by its `data-spot`. If it is on another tab, find that tab's button. */
const spot =
  (name: string): Find =>
  () => {
    const part = document.querySelector(`[data-spot="${name}"]`)
    if (!part || part.clientWidth > 0) return part
    return document.querySelector(`[data-tab-of="${part.closest('[data-side]')?.getAttribute('data-side')}"]`)
  }

/** Make a part of the window light up for a moment. */
function lightUp(find: Find): void {
  find()?.animate(
    [{ filter: 'brightness(1)' }, { filter: 'brightness(1.8) saturate(1.3)' }, { filter: 'brightness(1)' }],
    { duration: 800, easing: 'ease-out' },
  )
}

const RESULT = 2400 // How long a result such as "40%" is shown while RT talks about it, in milliseconds.

/** Show a result for a moment, and then the strands of RT's voice. Other shapes stay. */
function useBriefly(look: Look, shape: Shape): Shape {
  const [over, setOver] = useState('')
  const brief = look === 'speaking' && shape !== '' && shape !== 'icon:no'
  useEffect(() => {
    if (!brief) return setOver('')
    const timer = setTimeout(() => setOver(shape), RESULT)
    return () => clearTimeout(timer)
  }, [brief, shape])
  return brief && over === shape ? '' : shape
}

/** Send grains to whatever an action changed, once it is done. */
function useFlights(actions: ActionCard[], line: Line | undefined, handle: RefObject<OrbHandle | null>): void {
  const flown = useRef(new Set<string>())
  useEffect(() => {
    for (const { id, status, tool } of actions) {
      if (status !== 'done' || flown.current.has(id)) continue
      flown.current.add(id)
      const goal = spot(spotOf(tool))
      handle.current?.fly({ to: goal, landed: () => lightUp(goal) })
      if (tool === 'take_screenshot') handle.current?.burst(2.2)
    }
  }, [actions, handle])

  // What the user typed or said goes from the text box into RT, and RT's answer goes to the stage.
  const { key, role } = line ?? {}
  useEffect(() => {
    if (!key) return
    if (role === 'user') handle.current?.fly({ from: spot('box') })
    else handle.current?.fly({ to: spot('answer'), landed: () => lightUp(spot('answer')) })
  }, [key, role, handle])
}

interface OrbProps {
  look: Look
  shape: Shape // What the grains form, see shapes.ts.
  actions: ActionCard[]
  line: Line | undefined // The newest line of conversation.
  colours: string // The user's choice of colours.
  layout: string // Changes whenever something appears that moves RT, so a still picture can redraw.
  handle: RefObject<OrbHandle | null> // Gives the app a direct way to report loudness.
}

/** The canvas. */
export function Orb({ look, shape, actions, line, colours, layout, handle }: OrbProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [ready, setReady] = useState<'loading' | 'yes' | 'no'>('loading')
  const shown = useBriefly(look, shape)

  // Start once the fonts are loaded. Otherwise words would be formed in a wrong font.
  useEffect(() => {
    let stopped = false
    const motion = matchMedia('(prefers-reduced-motion: reduce)')
    /** Follow the Windows animation setting, also when it changes while RT is open. */
    const follow = () => handle.current?.setCalm(motion.matches)
    void Promise.all(['A', 'अ', 'અ'].map((letter) => document.fonts.load(`700 40px ${FONT}`, letter))).then(() => {
      if (stopped || !canvas.current) return
      handle.current = createOrb(canvas.current, slot)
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

  useEffect(() => handle.current?.recolour(), [colours, ready, handle])
  useEffect(() => handle.current?.show(look, shown), [look, shown, ready, handle])
  // A still picture must also follow its space, for example when a longer answer leaves less of it.
  useEffect(() => {
    const watcher = new ResizeObserver(() => handle.current?.refresh())
    const space = slot()
    if (space) watcher.observe(space) // It reports once at the start, too.
    return () => watcher.disconnect()
  }, [layout, handle])
  useFlights(actions, line, handle)

  return (
    <>
      {ready !== 'no' && <canvas ref={canvas} aria-hidden className="pointer-events-none fixed inset-0 h-full w-full" />}
      {/* Without WebGL there is no animation, so show the three languages as still text. */}
      {ready === 'no' && (
        <p aria-hidden className="pointer-events-none fixed inset-x-0 top-1/4 text-center text-6xl font-semibold">
          <span className="text-grain-2">अ</span> <span className="text-grain-3">અ</span>{' '}
          <span className="text-grain-4">A</span>
        </p>
      )}
    </>
  )
}
