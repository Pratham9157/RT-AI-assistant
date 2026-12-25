/**
 * The Settings screen, which also welcomes a new user.
 *
 * It covers the window, but the orb stays visible beside it when there is room, and spells the wake
 * word that is being recorded. Every change is sent at once, so there is nothing to save at the end.
 *
 * It is a native modal dialog like the approval. The browser puts the newest dialog on top, so a
 * question that arrives while this screen is open always wins, and gives the focus back afterwards.
 */
import { useEffect, useLayoutEffect, useRef, type Dispatch, type KeyboardEvent, type ReactNode, type RefObject, type SyntheticEvent } from 'react'
import type { ClientMessage } from '../events'
import { FailedIcon, MicIcon } from '../icons'
import { settingsNow, type Edits, type Input, type WindowState } from '../state'
import { AiSettings } from './AiSettings'
import { VoiceSettings } from './VoiceSettings'

interface SettingsScreenProps {
  state: WindowState
  connected: boolean
  demo: boolean
  notices: ReactNode // Connection trouble and problems, which would be hidden behind this screen.
  gear: RefObject<HTMLButtonElement | null> // Gets the focus when this screen closes.
  meter: RefObject<HTMLProgressElement | null>
  send: (message: ClientMessage) => boolean
  dispatch: Dispatch<Input>
}

/** The whole screen. App.tsx shows it only when the core has sent the settings. */
export function SettingsScreen({ state, connected, demo, notices, gear, meter, send, dispatch }: SettingsScreenProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const title = useRef<HTMLHeadingElement>(null)
  const shown = settingsNow(state)!
  const welcome = state.screen === 'welcome'
  const recording = state.recording?.status === 'speak'

  // Open above the window, which the browser then disables. The title gets the focus, so a screen
  // reader says where the user is, and pressing Enter by accident changes nothing.
  useLayoutEffect(() => {
    const element = dialog.current!
    element.showModal()
    title.current!.focus()
    return () => {
      element.close()
      gear.current?.focus()
    }
  }, [])

  // The core now checks again which AIs are ready, because the user may just have installed one.
  useEffect(() => void send({ type: 'open_settings' }), [])

  /** Change some settings. The rest is sent along, including changes made a moment ago. */
  function edit(edits: Edits): void {
    if (send({ type: 'save_settings', settings: { ...shown.settings, ...edits } })) dispatch({ kind: 'edited', edits })
  }

  /** Forget a recorded wake word. */
  function deleteWord(name: string): void {
    if (!send({ type: 'delete_word', name })) return
    dispatch({ kind: 'edited', edits: { recorded_words: shown.recorded_words.filter((each) => each !== name) } })
  }

  /** Start recording a wake word. Step 0 shows at once that something is happening. */
  function record(name: string): void {
    if (!send({ type: 'record_word', name })) return
    const event = { type: 'recording', name, status: 'speak', step: 0, steps: 0, text: '' } as const
    dispatch({ kind: 'event', event, now: performance.now() })
  }

  /** Cancel a recording. The core reports when the microphone is really off. */
  const stop = () => void send({ type: 'stop' })

  /** Close the screen, and make sure that nothing keeps recording. */
  function close(): void {
    if (recording) stop()
    // Saving once, even without a change, tells the core that this user has been welcomed.
    if (state.settings!.first_run) send({ type: 'save_settings', settings: shown.settings })
    dispatch({ kind: 'screen', screen: null })
  }

  /** Escape cancels a recording first, and closes the screen when nothing is being recorded. */
  function escape(event: SyntheticEvent): void {
    event.preventDefault() // React removes the dialog, not the browser.
    if (recording) stop()
    else close()
  }

  /** Handle the Escape key, unless it is held down or belongs to a word being typed. */
  function keyDown(event: KeyboardEvent): void {
    if (event.key !== 'Escape' || event.nativeEvent.isComposing) return
    if (event.repeat) event.preventDefault()
    else escape(event)
  }

  return (
    <dialog
      ref={dialog}
      aria-labelledby="settings-title"
      onKeyDown={keyDown}
      onCancel={escape}
      // During a question this screen fades out, because the orb's question mark appears behind it.
      className={`flex h-dvh max-h-none w-full max-w-none flex-col bg-dye text-ivory transition-opacity duration-300 backdrop:bg-transparent lg:bg-transparent ${
        state.questions.length > 0 ? 'opacity-0' : ''
      }`}
    >
      <header className="flex items-center gap-4 border-b border-seam px-8 py-4 compact:gap-2 compact:px-3 compact:py-2">
        <h2
          id="settings-title"
          ref={title}
          tabIndex={-1}
          className="wide shrink-0 text-2xl leading-tight font-bold outline-none compact:text-base"
        >
          {welcome ? 'Welcome to RT' : 'Settings'}
        </h2>
        {/* The orb may be hidden here, and the user must always know when RT listens. It is not read
            aloud during a recording, because RT could record the screen reader's voice. */}
        <p role={recording ? undefined : 'status'} className="flex min-w-0 flex-1 items-center gap-2 text-saffron compact:text-sm">
          {state.rt === 'listening' && (
            <>
              <MicIcon className="size-5 shrink-0" />
              <span>
                Listening<span className="compact:sr-only">. The microphone is on.</span>
              </span>
            </>
          )}
        </p>
        <button
          type="button"
          onClick={close}
          aria-label={welcome ? 'Close the welcome' : 'Close Settings'}
          title="Close"
          className="grid size-10 shrink-0 place-items-center rounded-full border border-thread hover:bg-raised compact:size-8"
        >
          <FailedIcon />
        </button>
      </header>

      <div className="min-h-0 flex-1 lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div data-orb-slot aria-hidden className="hidden lg:block" />
        <div className="flex h-full min-h-0 flex-col">
          {/* Above the scrolling part, so a problem is seen wherever the user is. Only a visible notice
              has an icon, and only then does it need space around it. */}
          <div className="mx-auto flex w-full max-w-2xl flex-col gap-2 has-[svg]:py-3 compact:px-3 compact:has-[svg]:py-2">
            {notices}
          </div>
          {/* `relative` keeps hidden texts for screen readers inside, or they would stretch the dialog. */}
          <div className="relative min-h-0 flex-1 overflow-y-auto px-8 py-6 compact:px-3 compact:py-3">
            <div className="mx-auto flex max-w-2xl flex-col gap-8 compact:gap-6">
              {demo && <p className="text-saffron">Demo: nothing is really saved. Please do not enter a real key.</p>}
              {welcome && (
                <p className="text-lg compact:text-base">
                  RT works in Hindi, Gujarati and English. To begin, it needs one AI from this list. Everything else can
                  wait, and the gear button brings you back here.
                </p>
              )}
              {/* Without the core nothing can be saved, so the controls are turned off until it is back. */}
              <fieldset disabled={!connected} className="contents">
                <AiSettings
                  shown={shown}
                  problems={state.problems}
                  onEdit={edit}
                  onKey={(provider, key) => send({ type: 'save_key', provider, key })}
                />
                <VoiceSettings
                  shown={shown}
                  recording={state.recording}
                  meter={meter}
                  onEdit={edit}
                  onRecord={record}
                  onStop={stop}
                  onDelete={deleteWord}
                />
              </fieldset>
              {welcome && (
                <button
                  type="button"
                  onClick={close}
                  className="min-h-12 rounded-md bg-ivory px-6 text-lg font-semibold text-dye hover:bg-white"
                >
                  Start using RT
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </dialog>
  )
}
