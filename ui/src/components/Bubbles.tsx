/**
 * The two sides of a conversation, for the stage and for the thread: the user's words in a lit capsule on
 * the right, and RT's mark beside its answer on the left.
 */
import { DeniedIcon, KeyboardIcon, MicIcon } from '../icons'
import type { Line } from '../state'
import { LANG, scriptOf } from '../text'

/** What the user said. The sign tells whether it was spoken or typed. On the stage a long text is cut short. */
export function Asked({ line, short = false }: { line: Line; short?: boolean }) {
  const Sign = line.typed ? KeyboardIcon : MicIcon
  return (
    <div className="capsule">
      <Sign className="mt-[0.25em] size-[1.1em] shrink-0 opacity-80" />
      <p lang={LANG[scriptOf(line.text)]} className={`min-w-0 leading-normal wrap-anywhere ${short ? 'line-clamp-2 compact:line-clamp-1' : 'whitespace-pre-wrap'}`}>
        <span className="sr-only">{line.typed ? 'You typed: ' : 'You said: '}</span>
        {line.text}
      </p>
    </div>
  )
}

/** RT's mark. It says who speaks without relying on colour or on the side. */
export function Mark() {
  return (
    <span aria-hidden className="mark wide">
      RT
    </span>
  )
}

/** Stands above an answer that says no. With an icon and words, so that it never depends on colour. */
export function Cannot() {
  return (
    <span className="mb-2 flex w-fit items-center gap-1.5 rounded-full border border-warn/50 bg-warn/10 px-3 py-0.5 text-sm font-semibold text-warn compact:mb-1 compact:px-2 compact:text-xs">
      <DeniedIcon className="size-4 compact:size-3.5" />
      Cannot do this
    </span>
  )
}
