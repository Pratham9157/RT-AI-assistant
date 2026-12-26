/**
 * The conversation: a stage of glass under RT.
 *
 * What the user said sits on its upper edge, and RT's answer stands large below it. Until the answer is
 * there, the same place says what RT is doing. Earlier exchanges lie behind it like a pile of cards, and
 * one button spreads them out, see Thread.tsx.
 *
 * It is plain text on purpose: replies can contain words from web pages, so nothing here becomes a
 * link or formatting.
 */
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import type { RtState } from '../events'
import { Icon, MicIcon } from '../icons'
import { exchangesOf, type ActionCard, type Exchange, type Line } from '../state'
import { LANG, scriptOf } from '../text'
import { clockAt } from '../time'
import { Arriving } from './AnimatedText'
import { Asked, Cannot, Mark } from './Bubbles'
import { Examples } from './Examples'
import { Thread } from './Thread'
import { Wave } from './Wave'
import { Working } from './Working'

const NO_ANSWER = 4000 // Milliseconds for which "No answer." stays.

/** What stands on the stage: the present exchange, all of them, or things the user can ask. */
type View = 'now' | 'earlier' | 'ideas'

interface ConversationProps {
  lines: Line[]
  rt: RtState
  talking: boolean // True during an open conversation, which has a bar of its own, see Talk.tsx.
  action: ActionCard | null // The newest action of the present request.
  ringing: boolean // True while a reminder rings.
  choice?: ReactNode // The question that RT asks now. It takes the place of the answer.
  state?: ReactNode // RT's state in words, for a small window. It stands where a large one has the time.
  stage: RefObject<HTMLElement | null>
  onTry: (example: string) => void
}

/** The stage, or a greeting when nothing has been said yet. */
export function Conversation({ lines, rt, talking, action, ringing, choice, state, stage, onTry }: ConversationProps) {
  const [chosen, setChosen] = useState<View>('now')
  const exchanges = exchangesOf(lines)
  const now = useOnStage(exchanges, rt)
  const hearing = rt === 'listening' && !talking
  // Something new was said, so the ideas have done their job. An open thread stays, and shows it too.
  useEffect(() => setChosen((old) => (old === 'ideas' ? 'now' : old)), [now?.key])

  if (!now && !choice) {
    // A reminder needs the room, and "What shall we do?" would be a strange thing to say beside it.
    if (ringing) return null
    return (
      <section aria-label="Conversation" className="flex w-full shrink-0 flex-col items-center gap-3 pb-2 compact:gap-1.5 compact:pb-1">
        <Greeting />
        {hearing ? <Hearing /> : <Examples gliding onTry={onTry} />}
      </section>
    )
  }
  const view = choice ? 'choice' : chosen
  const waiting = now?.asked !== undefined && !now.answer
  return (
    <section
      ref={stage}
      aria-label="Conversation"
      onKeyDown={(event) => event.key === 'Escape' && setChosen('now')}
      className={`relative mx-auto flex w-full max-w-2xl shrink-0 flex-col pb-7 transition-[max-height] duration-300 compact:pb-2.5 [@container_(max-height:6rem)]:hidden ${
        view === 'now' ? 'max-h-[72cqh] compact:max-h-[80cqh]' : view === 'choice' ? 'max-h-full' : 'max-h-[calc(100cqh-5.5rem)] compact:max-h-full'
      }`}
    >
      <Glass speaking={rt === 'speaking'} working={waiting && rt !== 'idle'} amber={view === 'choice' || (!waiting && now?.answer?.cannot === true)} behind={exchanges.length - 1} />
      {(view === 'now' || view === 'choice') && (
        // Half of it stands above the glass, so it looks fixed to the edge.
        <div className="relative z-10 grid min-h-5 shrink-0 justify-items-end pr-6 pl-16 text-lg *:[grid-area:1/1] compact:min-h-4 compact:pr-3 compact:pl-8 compact:text-sm">
          <AnimatePresence initial={false}>
            {hearing ? (
              <Hearing key="hearing" />
            ) : (
              now?.asked && (
                // It comes up from the text box, and the old one falls onto the pile.
                <Moving key={now.key} from={{ opacity: 0, y: 60, scale: 0.8 }}>
                  <Asked line={now.asked} short />
                </Moving>
              )
            )}
          </AnimatePresence>
        </div>
      )}
      <Growing view={view} now={`${now?.key} ${waiting}`}>
        {view === 'choice' && choice}
        {view === 'ideas' && (
          <div className="pt-5 pb-2 compact:pt-3">
            <h3 className="pb-3 text-lg font-semibold compact:pb-2 compact:text-base">Things you can ask</h3>
            <Examples onTry={onTry} />
          </div>
        )}
        {view === 'earlier' && <Thread exchanges={exchanges} rt={rt} action={action} />}
        {view === 'now' && (waiting ? <Working rt={rt} action={action} /> : <Answer line={now!.answer!} />)}
      </Growing>
      {view !== 'choice' && (
        <div className="relative flex shrink-0 items-center gap-2.5 px-7 pt-1.5 pb-4 text-sm text-quiet compact:px-3.5 compact:pt-0.5 compact:pb-2">
          {(!waiting && state) || (
            <>
              <Mark />
              <time className="tabular-nums">{clockAt((now!.answer ?? now!.asked!).at)}</time>
            </>
          )}
          <span className="ml-auto" />
          {!waiting && <Turn name="Ideas" on={view === 'ideas'} onTurn={(on) => setChosen(on ? 'ideas' : 'now')} />}
          {exchanges.length > 1 && (
            <Turn name={`${exchanges.length - 1} earlier`} on={view === 'earlier'} onTurn={(on) => setChosen(on ? 'earlier' : 'now')} />
          )}
        </div>
      )}
    </section>
  )
}

/**
 * The exchange that stands on the stage: the newest one. RT gives no answer to words that were not meant for
 * it, such as those of a TV. The user sees that for a moment, and then RT's last real answer comes back.
 */
function useOnStage(exchanges: Exchange[], rt: RtState): Exchange | undefined {
  const newest = exchanges.at(-1)
  const open = newest !== undefined && !newest.answer && rt === 'idle' ? newest.key : null
  const [over, setOver] = useState<number | null>(null)
  useEffect(() => {
    if (open === null) return
    const timer = setTimeout(() => setOver(open), NO_ANSWER)
    return () => clearTimeout(timer)
  }, [open])
  const answered = open !== null && over === open ? exchanges.findLast((each) => each.answer) : undefined
  return answered ?? newest
}

/** Something that springs into its place, and falls back towards the pile when it leaves. */
function Moving({ from, children }: { from: { opacity: number; y?: number; scale?: number }; children: ReactNode }) {
  return (
    <motion.div
      initial={from}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 40, scale: 0.92, transition: { duration: 0.18 } }}
      transition={{ type: 'spring', stiffness: 320, damping: 27 }}
      className="max-w-full min-w-0"
    >
      {children}
    </motion.div>
  )
}

/** In the place of the user's words while they speak: their own voice as moving lines. */
function Hearing() {
  return (
    <Moving from={{ opacity: 0, scale: 0.8 }}>
      <div className="capsule items-center">
        <MicIcon className="size-[1.1em] shrink-0" />
        <Wave />
        {/* The small window says it right beside this. */}
        <p className="compact:hidden">Listening</p>
      </div>
    </Moving>
  )
}

interface GlassProps {
  speaking: boolean
  working: boolean
  amber: boolean // RT asks something, or cannot do something. The grains are amber then, too.
  behind: number // How many exchanges there were before.
}

/** What everything stands on: the glass, the light on it, and the edges of the cards behind it. */
function Glass({ speaking, working, amber, behind }: GlassProps) {
  return (
    <div aria-hidden className="absolute inset-x-0 top-5 bottom-7 compact:top-4 compact:bottom-2.5">
      {[2, 1].map(
        (depth) =>
          behind >= depth && (
            // A new name each time, so they are pushed down when one more card comes onto the pile.
            <motion.span
              key={`${depth} ${behind}`}
              initial={{ y: -10 }}
              animate={{ y: 0 }}
              transition={{ type: 'spring', stiffness: 260, damping: 14, delay: 0.1 }}
              className={`absolute h-10 rounded-b-4xl border border-edge/45 bg-raised ${depth === 1 ? 'inset-x-5 -bottom-2 compact:-bottom-1.5' : 'inset-x-11 -bottom-4 opacity-60 compact:hidden'}`}
            />
          ),
      )}
      <div className={`glass absolute inset-0 rounded-4xl compact:rounded-3xl ${amber ? '[--shine:var(--color-warn)] [--trail:var(--color-warn)]' : '[--trail:var(--color-grain-3)]'}`}>
        <span data-loud className={`voice-light ${speaking ? '' : 'opacity-0!'}`} />
        {working && <span className="trail" />}
      </div>
      {/* The grains fly here when RT answers, and it lights up. */}
      <span data-spot="answer" className={`edge-light ${amber ? '[--shine:var(--color-warn)]' : ''}`} />
    </div>
  )
}

interface GrowingProps {
  view: string
  now: string // Changes with every new exchange and answer.
  children: ReactNode
}

/** The part between the user's words and the buttons. It grows with its content, up to the room there is. */
function Growing({ view, now, children }: GrowingProps) {
  const inside = useRef<HTMLDivElement>(null)
  const scroller = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState<number | 'auto'>('auto')
  const thread = view === 'earlier'
  const alone = thread || view === 'ideas' // Without the user's words above it.
  useLayoutEffect(() => {
    // More than the window has would only delay the way back.
    const watcher = new ResizeObserver(() => setHeight(Math.min(inside.current!.offsetHeight, innerHeight)))
    watcher.observe(inside.current!)
    return () => watcher.disconnect()
  }, [])
  // A new answer is read from its beginning. The thread keeps its place, in case the user reads in it.
  useLayoutEffect(() => {
    if (!thread) scroller.current!.scrollTop = 0
  }, [now, view, thread])
  return (
    <motion.div
      initial={false}
      animate={{ height }}
      transition={{ type: 'spring', stiffness: 260, damping: 32 }}
      className={`relative min-h-0 ${alone ? 'mt-5 compact:mt-4' : ''}`}
    >
      <div
        ref={scroller}
        tabIndex={0} // Lets keyboard users scroll with the arrow keys.
        role="group"
        aria-label={thread ? 'Everything that was said' : 'Newest words'}
        // In a reversed column the end is where scrolling begins, so the thread stays at its newest words by itself.
        className={`reading fade-ends flex h-full overflow-y-auto px-7 outline-offset-[-4px] rounded-3xl compact:px-3.5 ${thread ? 'flex-col-reverse [--reading-to:to_top]' : 'flex-col'}`}
      >
        <div ref={inside} className="grid shrink-0 *:[grid-area:1/1]">
          <AnimatePresence initial={false}>
            <motion.div
              key={view === 'now' ? now : view}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0, y: 24, scale: 0.96, transition: { duration: 0.18 } }}
              transition={{ duration: 0.3 }}
              className="min-w-0"
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </div>
      </div>
    </motion.div>
  )
}

/** Short answers are shown large. A long one needs smaller letters to stay readable. */
function sizeOf(text: string): string {
  if (text.length <= 48) return 'text-4xl leading-tight font-semibold low:text-3xl compact:text-2xl'
  if (text.length <= 130) return 'text-3xl leading-snug font-semibold low:text-2xl compact:text-lg'
  if (text.length <= 260) return 'text-2xl leading-snug font-medium low:text-xl compact:text-base'
  return 'text-xl leading-relaxed low:text-lg compact:text-base'
}

/** RT's answer. Its words arrive one after another, but not again when the user comes back from the thread. */
function Answer({ line }: { line: Line }) {
  const [fresh] = useState(() => performance.now() - line.at < 1000)
  return (
    <div className="pt-4 pb-2 compact:pt-1.5 compact:pb-1">
      <span className="sr-only">RT: </span>
      {line.cannot && <Cannot />}
      {/* `lang` makes screen readers use a Hindi or Gujarati voice. */}
      <p lang={LANG[scriptOf(line.text)]} className={`whitespace-pre-wrap text-pretty wrap-anywhere ${sizeOf(line.text)}`}>
        {fresh ? <Arriving text={line.text} /> : line.text}
      </p>
    </div>
  )
}

/** A button that turns the stage over to something else, and back. */
function Turn({ name, on, onTurn }: { name: string; on: boolean; onTurn: (on: boolean) => void }) {
  return (
    <button
      type="button"
      aria-expanded={on}
      onClick={() => onTurn(!on)}
      className="flex h-8 items-center gap-1 rounded-full border border-seam bg-page/50 pr-2 pl-3 font-medium text-ink transition-colors hover:border-edge hover:bg-raised compact:h-7 compact:pr-1.5 compact:pl-2.5 compact:text-xs"
    >
      {on ? 'Back' : name}
      <motion.span animate={{ rotate: on ? 0 : 180 }}>
        <Icon name="more" className="size-4" />
      </motion.span>
    </button>
  )
}

const GREETINGS = ['What shall we do?', 'क्या करना है?', 'શું કરવું છે?']

/** Shown at first use. The greeting changes from language to language, so users see that RT knows theirs. */
function Greeting() {
  const calm = useReducedMotion()
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    if (calm) return
    const timer = setInterval(() => setTurn((old) => (old + 1) % GREETINGS.length), 3600)
    return () => clearInterval(timer)
  }, [calm])
  const text = GREETINGS[turn]!
  return (
    <div className="grid h-24 place-items-center text-center text-5xl font-semibold low:h-16 low:text-4xl compact:h-14 compact:text-3xl">
      <p className="sr-only">Ask in Hindi, Gujarati or English.</p>
      <AnimatePresence mode="wait" initial={false}>
        <motion.p
          key={text}
          aria-hidden
          lang={LANG[scriptOf(text)]}
          exit={{ opacity: 0, y: -16, filter: 'blur(8px)' }}
          transition={{ duration: 0.3 }}
        >
          <Arriving text={text} />
        </motion.p>
      </AnimatePresence>
    </div>
  )
}
