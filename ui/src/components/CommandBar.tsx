/**
 * Where the user types, talks and stops RT.
 *
 * Stop is always in the same place and works whenever RT is connected, even if the window thinks
 * nothing is running, because stopping must never depend on a guess.
 */
import type { KeyboardEvent, RefObject, SyntheticEvent } from 'react'
import { MAX_TEXT, type RtState } from '../events'
import { MicIcon, SendIcon, StopIcon } from '../icons'

interface CommandBarProps {
  text: string
  onText: (text: string) => void
  onSend: () => void
  onListen: () => void
  onStop: () => void
  rt: RtState
  connected: boolean
  box: RefObject<HTMLTextAreaElement | null>
}

const ROUND = 'grid size-12 shrink-0 place-items-center rounded-full border transition-colors compact:size-10'

/** The microphone button, text box, Send and Stop. */
export function CommandBar({ text, onText, onSend, onListen, onStop, rt, connected, box }: CommandBarProps) {
  const listening = rt === 'listening'
  const length = [...text.trim()].length // Counted by character, as the core does.
  const tooLong = length > MAX_TEXT
  const canSend = connected && length > 0 && !tooLong

  /** Send with the button or the Enter key. */
  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    if (canSend) onSend()
  }

  /** Enter sends and Shift+Enter starts a new line. */
  function keyDown(event: KeyboardEvent): void {
    // While typing Hindi or Gujarati, Enter can also pick a suggested word. That must not send.
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    // Held down, it sends nothing more. The focus may just have come here from a reminder's button.
    if (event.repeat) event.preventDefault()
    else submit(event)
  }

  return (
    <form onSubmit={submit}>
      {tooLong && (
        <p role="alert" className="pb-2 text-sm text-madder">
          Too long: {length.toLocaleString('en')} of {MAX_TEXT.toLocaleString('en')} characters.
        </p>
      )}
      <div className="flex items-end gap-2">
        <button
          type="button"
          onClick={onListen}
          disabled={!connected}
          aria-label={listening ? 'Listening' : 'Talk to RT'}
          title={listening ? 'Listening' : 'Talk to RT (Ctrl + Win + R in any app)'}
          className={`${ROUND} ${
            listening
              ? 'border-saffron bg-saffron text-dye'
              : 'border-thread hover:bg-raised disabled:border-seam disabled:text-thread disabled:hover:bg-transparent'
          }`}
        >
          <MicIcon />
        </button>
        <div className="flex min-w-0 flex-1 items-end rounded-3xl border border-thread bg-deep/80 focus-within:border-ivory">
          <textarea
            ref={box}
            rows={1}
            value={text}
            onChange={(event) => onText(event.target.value)}
            onKeyDown={keyDown}
            aria-label="Type a command for RT"
            placeholder="Type to RT"
            autoComplete="off"
            className="field-sizing-content max-h-32 min-h-11.5 min-w-0 flex-1 resize-none bg-transparent py-2.5 pl-5 outline-none placeholder:text-mist compact:max-h-20 compact:min-h-9.5 compact:py-1.5 compact:pl-4"
          />
          <button
            type="submit"
            disabled={!canSend}
            aria-label="Send"
            title="Send"
            className="m-1 grid size-9.5 shrink-0 place-items-center rounded-full bg-ivory text-dye hover:bg-white disabled:bg-transparent disabled:text-thread compact:size-7.5"
          >
            <SendIcon />
          </button>
        </div>
        <button
          type="button"
          onClick={onStop}
          disabled={!connected}
          aria-label="Stop RT"
          title="Stop RT"
          className={`${ROUND} border-thread hover:border-madder hover:text-madder disabled:border-seam disabled:text-thread`}
        >
          <StopIcon />
        </button>
      </div>
    </form>
  )
}
