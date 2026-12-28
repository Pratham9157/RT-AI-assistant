/**
 * The Settings screen, which also welcomes a new user.
 *
 * Every change is sent at once, so there is nothing to save at the end. While a wake word is being
 * recorded, the grains beside this screen form it.
 */
import { useEffect, type Dispatch, type RefObject } from 'react'
import type { ClientMessage, Settings } from '../events'
import { settingsNow, type Edits, type Input, type WindowState } from '../state'
import { AiSettings } from './AiSettings'
import { ColourSettings } from './Colours'
import { CARD, Switch } from './controls'
import { Screen, type ScreenFrame } from './Screen'
import type { KeyProvider } from './KeyField'
import { VoiceSettings } from './VoiceSettings'

interface SettingsScreenProps {
  state: WindowState
  connected: boolean
  demo: boolean
  frame: ScreenFrame
  meter: RefObject<HTMLProgressElement | null>
  send: (message: ClientMessage) => boolean
  dispatch: Dispatch<Input>
  onEdit: (edits: Edits) => void // Changes some settings.
}

/** The whole screen. App.tsx shows it only when the core has sent the settings. */
export function SettingsScreen({ state, connected, demo, frame, meter, send, dispatch, onEdit }: SettingsScreenProps) {
  const shown = settingsNow(state)!
  const welcome = state.screen === 'welcome'
  const recording = state.recording?.status === 'speak'

  // The core now checks again which AIs are ready, because the user may just have installed one.
  useEffect(() => void send({ type: 'open_settings' }), [])

  /** Pass a key on. It is not kept anywhere in the window. */
  const saveKey = (provider: KeyProvider, key: string) => send({ type: 'save_key', provider, key })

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

  return (
    <Screen
      {...frame}
      name={welcome ? 'Welcome to RT' : 'Settings'}
      closing={welcome ? 'Close the welcome' : 'Close Settings'}
      onClose={close}
      onEscape={recording ? stop : close} // Escape cancels a recording first.
    >
      {demo && <p className="text-warn">Demo: nothing is really saved. Please do not enter a real key.</p>}
      {welcome && (
        <p className="text-lg compact:text-base">
          RT works in Hindi, Gujarati and English. To begin, it needs one AI from this list. Everything else can wait,
          and the gear button brings you back here.
        </p>
      )}
      {/* Without the core nothing can be saved, so the controls are turned off until it is back. */}
      <fieldset disabled={!connected} className="contents">
        <AiSettings shown={shown} problems={state.problems} onEdit={onEdit} onKey={saveKey} />
        <VoiceSettings
          shown={shown}
          problems={state.problems}
          onKey={saveKey}
          recording={state.recording}
          meter={meter}
          speaking={state.rt === 'speaking'}
          onTry={(voice) => send({ type: 'try_voice', voice })}
          onHush={() => send({ type: 'stop' })}
          onEdit={onEdit}
          onRecord={record}
          onStop={stop}
          onDelete={deleteWord}
        />
        <div className={CARD}>
          <ColourSettings value={shown.settings.colours} onChange={(colours) => onEdit({ colours })} />
        </div>
        <PcSettings settings={shown.settings} onEdit={onEdit} />
      </fieldset>
      {welcome && (
        <button
          type="button"
          onClick={close}
          className="min-h-13 rounded-full bg-ink px-6 text-lg font-semibold text-page hover:bg-white"
        >
          Start using RT
        </button>
      )}
    </Screen>
  )
}

/** When RT asks, what it may see on this PC, and when it opens. */
function PcSettings({ settings, onEdit }: { settings: Settings; onEdit: (edits: Edits) => void }) {
  return (
    <section aria-labelledby="pc-title" className={`${CARD} flex flex-col gap-6`}>
      <h3 id="pc-title" className="text-2xl font-semibold compact:text-xl">
        This PC
      </h3>
      <Switch
        label="Only ask before dangerous actions"
        about="RT then opens, plays, searches, types and clicks at once. It still asks before it deletes, sends, buys, installs or signs in, before it shuts the PC down or runs a command, and when it cannot tell what a button does. Off means that it asks before every click and every text."
        on={settings.only_ask_if_dangerous}
        onChange={(on) => onEdit({ only_ask_if_dangerous: on })}
      />
      <Switch
        label="Let RT see windows"
        about="When a window has no text that RT can read, such as a photo or a game, RT can send a picture of that window to an AI. The picture can show private things. RT asks you each time, unless it only asks before dangerous actions."
        on={settings.pictures_enabled}
        onChange={(on) => onEdit({ pictures_enabled: on })}
      />
      <Switch
        label="Open RT when Windows starts"
        about="RT opens by itself in the taskbar after you sign in. Reminders ring only while RT is open."
        on={settings.start_with_windows}
        onChange={(on) => onEdit({ start_with_windows: on })}
      />
    </section>
  )
}
