/**
 * Where the user types, talks and stops RT.
 *
 * Stop is always in the same place and works whenever RT is connected, even if the window thinks
 * nothing is running, because stopping must never depend on a guess.
 */
import { useState, type KeyboardEvent, type ReactNode, type RefObject, type SyntheticEvent } from 'react'
import { MAX_TEXT, type RtState } from '../events'
import { MicIcon, SendIcon, StopIcon, TalkIcon } from '../icons'

interface CommandBarProps {
  text: string
  onText: (text: string) => void
  onSend: () => void
  onListen: () => void
  onTalk: () => void // Begins or ends an open conversation.
  onStop: () => void
  rt: RtState
  talking: boolean
  choosing: boolean // True while RT waits for an answer, which can be typed here.
  connected: boolean
  box: RefObject<HTMLTextAreaElement | null>
  children?: ReactNode // What stands before the text, such as the choice of the AI.
}

const ROUND = 'grid size-11 shrink-0 place-items-center rounded-full transition active:scale-90 compact:size-9'

/** One long glass pill with the text box, the microphone, Send and Stop. */
export function CommandBar(props: CommandBarProps) {
  const { text, onText, onSend, onListen, onTalk, onStop, rt, talking, choosing, connected, box, children } = props
  const [focused, setFocused] = useState(false)
  const listening = rt === 'listening'
  const busy = rt !== 'idle'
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
        <p role="alert" className="pb-2 text-center text-sm text-bad">
          Too long: {length.toLocaleString('en')} of {MAX_TEXT.toLocaleString('en')} characters.
        </p>
      )}
      <div data-spot="box" className="relative">
        <span aria-hidden className="halo" data-on={focused || busy || talking || undefined} />
        <div className="relative flex items-end gap-1.5 rounded-[1.875rem] border border-edge bg-page/95 p-1.75 focus-within:border-ink compact:gap-1 compact:p-1.25">
          {children}
          <textarea
            ref={box}
            rows={1}
            value={text}
            onChange={(event) => onText(event.target.value)}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            onKeyDown={keyDown}
            aria-label={choosing ? 'Type your answer for RT' : 'Type a command for RT'}
            placeholder={choosing ? 'Your answer' : 'Type to RT'}
            autoComplete="off"
            className="field-sizing-content max-h-32 min-h-11 min-w-0 flex-1 resize-none bg-transparent px-3 py-2 text-lg outline-none placeholder:text-quiet compact:max-h-20 compact:min-h-9 compact:px-2.5 compact:py-1.5 compact:text-base"
          />
          <button
            type="button"
            onClick={onListen}
            disabled={!connected}
            aria-label={listening ? 'Listening' : 'Talk to RT'}
            title={listening ? 'Listening' : 'Talk to RT (Ctrl + Win + R in any app)'}
            className={`${ROUND} ${listening ? 'bg-warn text-page' : 'bg-ink/10 hover:bg-ink/20 disabled:bg-transparent disabled:text-edge'}`}
          >
            <MicIcon />
          </button>
          <button
            type="button"
            onClick={onTalk}
            disabled={!connected}
            aria-pressed={talking}
            aria-label="Keep listening"
            title={talking ? 'End the conversation' : 'Keep listening: talk to RT without the wake word'}
            className={`${ROUND} ${talking ? 'powder shadow-[0_0_20px_-2px_var(--color-grain-2)]' : 'bg-ink/10 hover:bg-ink/20 disabled:bg-transparent disabled:text-edge'}`}
          >
            <TalkIcon />
          </button>
          <button
            type="submit"
            disabled={!canSend}
            aria-label="Send"
            title="Send"
            className={`${ROUND} bg-ink text-page hover:bg-white disabled:bg-transparent disabled:text-edge`}
          >
            <SendIcon />
          </button>
          <button
            type="button"
            onClick={onStop}
            disabled={!connected}
            aria-label="Stop RT"
            title="Stop RT"
            className={`${ROUND} border hover:border-bad hover:bg-bad hover:text-page disabled:border-seam disabled:text-edge disabled:hover:bg-transparent ${
              busy ? 'border-bad text-bad' : 'border-edge'
            }`}
          >
            <StopIcon />
          </button>
        </div>
      </div>
    </form>
  )
}
