/**
 * The yes-or-no question before a risky action. This is a safety feature, so the rules are strict:
 *
 * - The exact action and every argument are shown as plain text, with invisible characters marked.
 * - "No" has the focus, so pressing Enter by accident never approves anything.
 * - "Yes" is never where Stop, the microphone or Send was. In a small window the question covers
 *   them, and someone who aims for Stop must not say yes. "No" fills the bottom, "Yes" is above it.
 * - Clicks are ignored for half a second when the question appears or its buttons move, because the
 *   user may have aimed at something else.
 * - Escape means no. Silence means no.
 *
 * The core makes the final decision. This window only reports what the user chose.
 */
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { nameOfTool } from '../describe'
import { AlertIcon } from '../icons'
import type { Question } from '../state'
import { reveal } from '../text'

/** How long clicks are ignored after the buttons appear or move, in milliseconds. */
export const GUARD = 500

/** Why RT is asking, in plain words. */
const REASONS: Record<Question['reason'], string> = {
  risky: 'RT always asks before actions that could lose data, send something or run a program.',
  after_untrusted_text:
    'RT has just read text from a web page, a file or the screen. That text could try to trick RT, so check that you really want this.',
}

interface ApprovalProps {
  question: Question
  others: number // How many more questions are waiting after this one.
  listening: boolean // True while the microphone is on.
  demo: boolean
  onAnswer: (id: string, approved: boolean) => void
}

/** One question. Give it key={question.id}, so each question starts with a fresh half second. */
export function Approval({ question, others, listening, demo, onAnswer }: ApprovalProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const no = useRef<HTMLButtonElement>(null)
  const buttons = useRef<HTMLDivElement>(null)
  const stillSince = useRef(Infinity) // Infinity means "not on screen here yet", so no click counts.
  const [still, setStill] = useState(false) // The same for the eye: the buttons are faint at first.
  const answered = useRef(false)
  const secondsLeft = useSecondsLeft(question.deadline)
  const expired = secondsLeft <= 0

  // Open as a modal dialog. The browser then keeps focus inside and disables the page behind it.
  useLayoutEffect(() => {
    const element = dialog.current!
    element.showModal()
    no.current!.focus()
    return () => element.close() // Gives the focus back to where it was.
  }, [])

  // Start the half second only when the buttons have really been drawn, and again each time they
  // move, for example because the window was resized. A hidden window draws nothing, so a click made
  // while bringing it back cannot count either.
  useLayoutEffect(() => {
    let before = ''
    let frame = requestAnimationFrame(function look() {
      const { x, y, width, height } = buttons.current!.getBoundingClientRect()
      const place = [x, y, width, height].join()
      if (place !== before) {
        stillSince.current = Infinity // The new place is drawn only after this function.
        setStill(false)
      } else if (stillSince.current === Infinity) {
        stillSince.current = performance.now()
        setStill(true)
      }
      before = place
      frame = requestAnimationFrame(look)
    })
    return () => cancelAnimationFrame(frame)
  }, [])

  /** Report the answer once. */
  function answer(approved: boolean): void {
    if (answered.current) return
    answered.current = true
    onAnswer(question.id, approved)
  }

  /** Handle a click on Yes or No, unless it came too early or too late. */
  function click(event: MouseEvent, approved: boolean): void {
    // timeStamp is when the user clicked. The current time could be later if the PC is busy.
    if (event.timeStamp - stillSince.current < GUARD) return
    // Checked again here because the shown seconds can be a moment behind.
    if (approved && performance.now() >= question.deadline) return
    answer(approved)
  }

  const args = Object.entries(question.args)
  const ready = still ? 'arming' : 'opacity-25' // Shows that clicks do not count yet.
  return (
    <dialog
      ref={dialog}
      role="alertdialog"
      aria-labelledby="ask-title"
      aria-describedby="ask-reason ask-exact"
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return
        event.preventDefault() // The window closes this question itself, after answering.
        answer(false)
      }}
      // The browser can also ask to close the dialog in other ways. All of them mean no.
      onCancel={(event) => {
        event.preventDefault()
        answer(false)
      }}
      className="m-auto flex h-dvh max-h-none w-full max-w-xl flex-col justify-center bg-transparent p-4 text-ivory backdrop:bg-transparent compact:p-0"
    >
      {/* The orb moves here and becomes a question mark. In a low window it gives up its place,
          because seeing the exact values matters more. */}
      <div data-orb-slot aria-hidden className="h-52 min-h-24 shrink compact:hidden [@media(max-height:639px)]:hidden" />
      <div className="flex min-h-0 flex-col gap-4 rounded-lg border border-thread bg-raised p-6 compact:h-full compact:justify-end compact:gap-2 compact:rounded-none compact:border-0 compact:p-3">
        <div>
          <h2 id="ask-title" className="flex items-center gap-2 text-2xl leading-tight font-semibold compact:text-lg">
            <AlertIcon className="size-6 shrink-0 text-saffron compact:size-5" />
            Allow RT to do this?
          </h2>
          {demo && <p className="mt-1 text-sm text-saffron">Demo: nothing will really happen.</p>}
          {/* The label under the orb is covered now, and the user must always know this. */}
          {listening && <p className="mt-1 text-sm text-saffron">Listening. Say “yes, do it” or “no”.</p>}
          {others > 0 && <p className="mt-1 text-sm text-mist">{others} more to answer after this one.</p>}
        </div>

        <ScrollToSee>
          <div id="ask-exact">
            {/* Left out when compact, to leave more room for the exact values. */}
            <p className="text-lg font-medium compact:hidden">{nameOfTool(question.tool)}</p>
            <Exact tool={question.tool} args={args} />
          </div>
          <p id="ask-reason" className="mt-3 text-mist compact:mt-2 compact:text-sm">
            {REASONS[question.reason] ?? 'RT needs your permission for this action.'}
          </p>
        </ScrollToSee>

        {/* In a small window this stays at the bottom, so "No" is exactly where Stop was. "Yes" is on
            the left, far from Stop and from the button that closes a message. */}
        <div ref={buttons} className="grid shrink-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-3 compact:mt-auto compact:gap-2">
          <button
            type="button"
            disabled={expired}
            onClick={(event) => click(event, true)}
            className={`${ready} min-h-12 rounded-md border border-saffron px-6 text-lg font-semibold text-saffron hover:bg-saffron/15 disabled:border-thread disabled:text-mist compact:min-h-10 compact:px-4 compact:text-base`}
          >
            Yes, do it
          </button>
          <TimeLeft secondsLeft={secondsLeft} total={question.expires_in} />
          <button
            ref={no}
            type="button"
            onClick={(event) => click(event, false)}
            className={`${ready} col-span-2 min-h-12 rounded-md bg-ivory px-4 text-lg font-semibold text-dye hover:bg-white compact:min-h-10 compact:text-base`}
          >
            No
          </button>
        </div>
      </div>
    </dialog>
  )
}

/** The action's real name and every argument, exactly as the core sent them. */
function Exact({ tool, args }: { tool: string; args: [string, unknown][] }) {
  return (
    <dl className="mt-2 flex flex-col gap-2 rounded-md bg-deep p-3 font-exact text-sm">
      <Row name="action" value={tool} />
      {args.map(([name, value]) => (
        <Row key={name} name={name} value={typeof value === 'string' ? value : JSON.stringify(value, null, 2)} />
      ))}
      {args.length === 0 && <p className="text-mist">No other details.</p>}
    </dl>
  )
}

/** One name and value. `isolate` stops right-to-left text from changing the text around it. */
function Row({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-mist">{name}</dt>
      <dd className="isolate-text whitespace-pre-wrap wrap-anywhere">
        {value === '' ? (
          <span className="text-mist">(empty)</span>
        ) : (
          reveal(value).map((piece, i) =>
            piece.hidden ? (
              <mark key={i} className="bg-saffron/25 text-saffron">
                {piece.text}
              </mark>
            ) : (
              piece.text
            ),
          )
        )}
      </dd>
    </div>
  )
}

/** A scrolling area that clearly says when there is more to read below. */
function ScrollToSee({ children }: { children: ReactNode }) {
  const area = useRef<HTMLDivElement>(null)
  const [more, setMore] = useState(false)

  /** Check whether any content is still below the visible part. */
  function check(): void {
    const el = area.current!
    setMore(el.scrollHeight - el.scrollTop - el.clientHeight > 4)
  }

  // Check at the start and whenever the size changes, for example when the window is resized.
  useLayoutEffect(() => {
    const watcher = new ResizeObserver(check)
    watcher.observe(area.current!)
    return () => watcher.disconnect()
  }, [])

  return (
    <div className="flex min-h-0 flex-col">
      <div ref={area} onScroll={check} tabIndex={0} role="region" aria-label="Exact details" className="min-h-0 overflow-y-auto">
        {children}
      </div>
      {more && (
        <button
          type="button"
          onClick={() => area.current!.scrollBy({ top: area.current!.clientHeight * 0.8, behavior: 'smooth' })}
          className="mt-1 rounded-sm border border-saffron/60 px-2 py-1 text-sm font-medium text-saffron hover:bg-saffron/15"
        >
          There is more below. Show it.
        </button>
      )}
    </div>
  )
}

/** The time left, as words and as a shrinking bar. */
function TimeLeft({ secondsLeft, total }: { secondsLeft: number; total: number }) {
  const words =
    secondsLeft > 0 ? `${secondsLeft} s left. No answer means no.` : 'Time is up, so the answer is no.'
  return (
    <div>
      <p className="text-sm text-mist tabular-nums">{words}</p>
      <progress aria-hidden max={total} value={Math.max(0, secondsLeft)} className="time-bar mt-1 block h-1 w-full" />
      {/* Read aloud only twice, because a voice counting every second would hide everything else. */}
      <p role="status" className="sr-only">
        {secondsLeft <= 0 ? words : secondsLeft <= 10 ? '10 seconds left. No answer means no.' : ''}
      </p>
    </div>
  )
}

/** Count down to a moment on the performance.now() clock, in whole seconds. */
function useSecondsLeft(deadline: number): number {
  /** Rounded up, so it shows 0 only when the time is really over. */
  const left = () => Math.max(0, Math.ceil((deadline - performance.now()) / 1000))
  const [seconds, setSeconds] = useState(left)
  useEffect(() => {
    // Four times a second keeps the number close to the truth without much work.
    const timer = setInterval(() => setSeconds(left()), 250)
    return () => clearInterval(timer)
  }, [deadline])
  return seconds
}
