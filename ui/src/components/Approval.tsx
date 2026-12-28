/**
 * The yes-or-no question before a risky action. This is a safety feature, so the rules are strict:
 *
 * - The exact action and every argument are shown as plain text, with invisible characters marked.
 * - "No" has the focus, so pressing Enter by accident never approves anything.
 * - "Yes" is never where Stop, the microphone, Send, or a reminder's buttons were. In a small window
 *   the question covers them, and someone who aims for Stop must not say yes. "No" fills the bottom,
 *   "Yes" is above it. `npm run test:layout` checks this in a real browser.
 * - Clicks are ignored for half a second when the question appears or its buttons move, because the
 *   user may have aimed at something else. See useStill.ts.
 * - Escape means no. Silence means no.
 *
 * The core makes the final decision. This window only reports what the user chose.
 */
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react'
import { nameOfTool } from '../describe'
import { AlertIcon } from '../icons'
import type { Question } from '../state'
import { reveal } from '../text'
import { Groups } from './Groups'
import { useStill } from './useStill'

/** Why RT is asking, in plain words. */
const REASONS: Record<Question['reason'], string> = {
  risky: 'RT always asks before actions that could lose data, send something or run a program.',
  after_untrusted_text:
    'RT has just read text from a web page, a file or the screen. That text could try to trick RT, so check that you really want this.',
  overheard: 'In an open conversation RT also hears other people, a TV or a video. So check that this came from you.',
}

/** The reason if the action is harmless. RT asks only because of the setting, so the user should know of it. */
const STEP_BY_STEP =
  'RT asks before every step now. If that is too often, turn on “Only ask before dangerous actions” in Settings.'

interface ApprovalProps {
  question: Question
  others: number // How many more questions are waiting after this one.
  listening: boolean // True while the microphone is on.
  demo: boolean
  groups: { name: string; count: number }[] // What sorting a folder would do, see Groups.tsx.
  onAnswer: (id: string, approved: boolean) => void
  children?: ReactNode // The texts for screen readers. They only hear what is inside the open dialog.
}

/** One question. Give it key={question.id}, so each question starts with a fresh half second. */
export function Approval({ question, others, listening, demo, groups, onAnswer, children }: ApprovalProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const no = useRef<HTMLButtonElement>(null)
  const buttons = useRef<HTMLDivElement>(null)
  const { ready, early } = useStill(buttons)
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

  /** Report the answer once. */
  function answer(approved: boolean): void {
    if (answered.current) return
    answered.current = true
    onAnswer(question.id, approved)
  }

  /** Handle a click on Yes or No, unless it came too early or too late. */
  function click(event: MouseEvent, approved: boolean): void {
    if (early(event)) return
    // Checked again here because the shown seconds can be a moment behind.
    if (approved && performance.now() >= question.deadline) return
    answer(approved)
  }

  const args = Object.entries(question.args)
  return (
    <dialog
      ref={dialog}
      role="alertdialog"
      aria-labelledby="ask-title"
      aria-describedby={`${question.whole_task ? 'ask-whole ' : ''}ask-reason ask-exact`}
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
      className="m-auto flex h-dvh max-h-none w-full max-w-xl flex-col justify-center bg-transparent p-4 text-ink backdrop:bg-transparent compact:p-0"
    >
      {/* RT moves here and forms the picture of the action, in amber. It gives up its place first,
          because seeing the exact values matters more. */}
      <div data-orb-slot aria-hidden className="h-52 min-h-24 shrink-[99] compact:hidden [@media(max-height:639px)]:hidden" />
      <div className="relative flex min-h-0 flex-col gap-4 rounded-4xl glass bg-plate [--shine:var(--color-warn)] p-6 compact:h-full compact:justify-end compact:gap-2 compact:rounded-none compact:border-0 compact:p-3">
        {/* Light runs around the edge, but nothing in here ever moves. See useStill.ts for the reason. */}
        <span aria-hidden className="trail compact:hidden" />
        <div>
          <h2 id="ask-title" className="flex items-center gap-2 text-2xl leading-tight font-semibold compact:text-lg">
            <AlertIcon className="size-6 shrink-0 text-warn compact:size-5" />
            Allow RT to do this?
          </h2>
          {demo && <p className="mt-1 text-sm text-warn">Demo: nothing will really happen.</p>}
          {/* The label of the window is covered now, and the user must always know this. */}
          {listening && (
            <p className="mt-1 text-sm text-warn">
              Listening. {question.by_click ? 'You can say “no”.' : 'Say “yes, do it”, “हाँ, कर दो”, “હા, કરી દે” or “no”.'}
            </p>
          )}
          {question.by_click && (
            <p className="mt-1 text-sm text-warn">Only a click counts as a yes here. RT has opened something that could speak.</p>
          )}
          {/* Up here and never scrolled away, because this yes is worth more than others. */}
          {question.whole_task && (
            <p id="ask-whole" className="mt-1.5 leading-snug compact:mt-1 compact:text-sm">
              <strong className="font-semibold">Yes counts for this whole task:</strong> also for the next clicks and typing in this
              window. RT asks again before it sends, pays or deletes anything.
            </p>
          )}
          {others > 0 && <p className="mt-1 text-sm text-quiet">{others} more to answer after this one.</p>}
        </div>

        <ScrollToSee>
          <div id="ask-exact">
            {/* Left out when compact, to leave more room for the exact values. */}
            <p className="text-lg font-medium compact:hidden">{nameOfTool(question.tool)}</p>
            <Exact tool={question.tool} args={args} />
          </div>
          <p id="ask-reason" className="mt-3 text-quiet compact:mt-2 compact:text-sm">
            {question.dangerous || question.reason === 'overheard'
              ? (REASONS[question.reason] ?? 'RT needs your permission for this action.')
              : STEP_BY_STEP}
            {/* A note lasts, so the user must know that this yes counts for more than one moment. */}
            {question.tool === 'remember' && ' The AI then gets this note with every request from now on, without this warning.'}
          </p>
          {/* Below the reason, or in a low window it would push a warning out of sight. */}
          <Groups groups={groups} />
        </ScrollToSee>

        {/* In a small window this stays at the bottom, so "No" is exactly where Stop was. "Yes" is on
            the left, far from Stop and from the button that closes a message. */}
        <div ref={buttons} className="grid shrink-0 grid-cols-[auto_minmax(0,1fr)] items-center gap-3 compact:mt-auto compact:gap-2">
          <button
            type="button"
            disabled={expired}
            onClick={(event) => click(event, true)}
            className={`${ready} min-h-13 rounded-full border border-warn px-7 text-lg font-semibold text-warn hover:bg-warn/15 disabled:border-edge disabled:text-quiet compact:min-h-10 compact:px-4 compact:text-base`}
          >
            Yes, do it
          </button>
          <TimeLeft secondsLeft={secondsLeft} total={question.expires_in} />
          <button
            ref={no}
            type="button"
            onClick={(event) => click(event, false)}
            className={`${ready} col-span-2 min-h-13 rounded-full bg-ink px-4 text-lg font-semibold text-page hover:bg-white compact:min-h-10 compact:text-base`}
          >
            No
          </button>
        </div>
      </div>
      {children}
    </dialog>
  )
}

/** The action's real name and every argument, exactly as the core sent them. */
function Exact({ tool, args }: { tool: string; args: [string, unknown][] }) {
  return (
    <dl className="mt-2 flex flex-col gap-2 rounded-2xl bg-well p-4 font-exact compact:p-3 text-sm">
      <Row name="action" value={tool} />
      {args.map(([name, value]) => (
        // What a command is for comes from the AI, and is not checked by anybody.
        <Row key={name} name={name === 'purpose' ? "purpose, in the AI's words" : name} value={typeof value === 'string' ? value : JSON.stringify(value, null, 2)} />
      ))}
      {args.length === 0 && <p className="text-quiet">No other details.</p>}
    </dl>
  )
}

/** One name and value. `isolate` stops right-to-left text from changing the text around it. */
function Row({ name, value }: { name: string; value: string }) {
  return (
    // In a small window side by side, so that more of them can be seen at once.
    <div className="compact:grid compact:grid-cols-[auto_minmax(0,1fr)] compact:items-baseline compact:gap-2.5">
      <dt className="text-xs text-quiet">{name}</dt>
      <dd className="isolate-text whitespace-pre-wrap wrap-anywhere">
        {value === '' ? (
          <span className="text-quiet">(empty)</span>
        ) : (
          reveal(value).map((piece, i) =>
            piece.hidden ? (
              <mark key={i} className="bg-warn/25 text-warn">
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
          className="mt-1 rounded-full border border-warn/60 px-3 py-1 text-sm font-medium text-warn hover:bg-warn/15"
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
      <p className="text-sm text-quiet tabular-nums">{words}</p>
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
