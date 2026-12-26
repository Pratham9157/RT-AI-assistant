/**
 * The voice part of Settings: the language, spoken replies and their voice, and the words that wake RT.
 *
 * Each voice can be heard before it is chosen, because no description of a voice replaces listening to it.
 */
import { useEffect, useId, useRef, useState, type ReactNode, type RefObject, type SyntheticEvent } from 'react'
import type { Recording, Settings, SettingsShown, VoiceName } from '../events'
import { AlertIcon, DoneIcon, FailedIcon, HearIcon } from '../icons'
import { MOST_WORDS, wordProblem } from '../settings'
import type { Edits, Problem } from '../state'
import { LANG, scriptOf } from '../text'
import { BUTTON, CARD, Choice, FIELD, Switch } from './controls'
import { KeyField, type KeyProvider } from './KeyField'

// Each language is shown with its first letter.
const LANGUAGES: { value: Settings['language']; name: string; own?: string; letters: ReactNode }[] = [
  {
    value: 'auto',
    name: 'Automatic',
    letters: (
      <>
        <span className="text-grain-2">अ</span>
        <span className="text-grain-3">અ</span>
        <span className="text-grain-4">A</span>
      </>
    ),
  },
  { value: 'hi', name: 'Hindi', own: 'हिन्दी', letters: <span className="text-grain-2">अ</span> },
  { value: 'gu', name: 'Gujarati', own: 'ગુજરાતી', letters: <span className="text-grain-3">અ</span> },
  { value: 'en', name: 'English', letters: <span className="text-grain-4">A</span> },
]

/** The voices in groups. The words about them say only what is certain. How they sound is for the user to judge. */
const VOICES: { about: string; sarvam?: true; voices: { value: VoiceName; name: string; who: string }[] }[] = [
  {
    about:
      'From Sarvam, a company in India. Made for Hindi, Gujarati and Indian English, also mixed in one sentence. They need your own key, and a new account gets some free credits. The text of the replies then goes to Sarvam, which may use it to improve its AI unless you opt out there.',
    sarvam: true,
    voices: [
      { value: 'priya', name: 'Priya', who: 'Woman' },
      { value: 'ritu', name: 'Ritu', who: 'Woman' },
      { value: 'ratan', name: 'Ratan', who: 'Man' },
      { value: 'shubh', name: 'Shubh', who: 'Man' },
    ],
  },
  {
    about:
      'From Microsoft, free and without a key. One voice for all three languages, but not made for Gujarati, so listen to that part.',
    voices: [
      { value: 'ava', name: 'Ava', who: 'Woman' },
      { value: 'emma', name: 'Emma', who: 'Woman' },
      { value: 'andrew', name: 'Andrew', who: 'Man' },
      { value: 'brian', name: 'Brian', who: 'Man' },
    ],
  },
  {
    about: 'Also from Microsoft. Another speaker for each language, all from India, also a real Gujarati one.',
    voices: [
      { value: 'swara', name: 'Swara', who: 'Woman' },
      { value: 'madhur', name: 'Madhur', who: 'Man' },
    ],
  },
]

interface VoiceSettingsProps {
  shown: SettingsShown
  problems: Problem[]
  onKey: (provider: KeyProvider, key: string) => boolean
  recording: Recording | null
  meter: RefObject<HTMLProgressElement | null>
  speaking: boolean // True while RT speaks, also when the user tries a voice.
  onTry: (voice: VoiceName) => void
  onHush: () => void
  onEdit: (edits: Edits) => void
  onRecord: (name: string) => void
  onStop: () => void
  onDelete: (name: string) => void // Removes a recorded word.
}

/** Everything about listening and speaking. */
export function VoiceSettings(props: VoiceSettingsProps) {
  const { shown, problems, onKey, recording, meter, speaking, onTry, onHush, onEdit, onRecord, onStop, onDelete } = props
  const { settings, recorded_words: recorded, voice } = shown
  const typed = settings.wake_words
  const count = typed.length + recorded.length
  // Without any wake word RT could never wake, so the last one must stay while the wake word is on.
  const locked = settings.wake_word_enabled && count <= 1
  const busy = recording?.status === 'speak'
  const [tried, setTried] = useState<VoiceName | null>(null) // The voice whose play button was pressed last.
  const wakeWord = typed[0] ?? recorded[0] ?? 'RT'

  return (
    <section aria-labelledby="voice-title" className={`${CARD} flex flex-col gap-6`}>
      <div>
        <h3 id="voice-title" className="text-2xl font-semibold compact:text-xl">
          Voice
        </h3>
        {!voice && (
          <p className="mt-1 flex items-start gap-2">
            <AlertIcon className="mt-0.5 size-5 shrink-0 text-warn" />
            RT was started without voice, so it cannot listen, speak or record now. You can still choose, and RT will
            follow it the next time it starts with voice.
          </p>
        )}
      </div>

      <fieldset aria-describedby="language-about">
        <legend className="text-lg font-medium compact:text-base">The language you speak</legend>
        <p id="language-about" className="text-sm text-quiet">
          Automatic understands all three, one after the other. If you only ever use one, choosing it is more certain.
        </p>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {LANGUAGES.map(({ value, name, own, letters }) => (
            <Choice
              key={value}
              group="language"
              checked={settings.language === value}
              onChoose={() => onEdit({ language: value })}
            >
              <span aria-hidden className="text-2xl leading-none font-semibold whitespace-nowrap compact:text-xl">
                {letters}
              </span>
              <span className="min-w-0 flex-1 leading-snug">
                {own && (
                  <span lang={value} className="block">
                    {own}
                  </span>
                )}{' '}
                {name}
              </span>
            </Choice>
          ))}
        </div>
      </fieldset>

      {/* Closer together than the other settings, because the voice belongs to the switch. */}
      <div className="flex flex-col gap-3">
        <Switch
          label="Spoken replies"
          about="RT reads its replies aloud. Their text goes to the online service of the voice you choose. When this is off, replies only appear on the screen, and you can only allow something with a click."
          on={settings.voice_replies}
          onChange={(on) => onEdit({ voice_replies: on })}
        />
        {/* Without spoken replies the voice would change nothing, so the text says what to do first. */}
        <fieldset disabled={!settings.voice_replies} aria-describedby="speaker-about">
          <legend className="font-medium">RT’s voice</legend>
          <p id="speaker-about" className="text-sm text-quiet">
            {settings.voice_replies
              ? 'Press play to hear one. In Hindi and Gujarati, RT speaks of itself as a woman or a man to match.'
              : 'Turn on spoken replies to choose a voice.'}
          </p>
          {VOICES.map(({ about, sarvam, voices }) => (
            <div key={about} className="mt-3">
              <p className="text-sm text-quiet">{about}</p>
              {sarvam && (
                <KeyField
                  provider="sarvam"
                  name="Sarvam"
                  address="indus.sarvam.ai/key-management"
                  shown={shown}
                  problems={problems}
                  onKey={onKey}
                />
              )}
              {/* Without a key these voices could only be replaced by others, so they cannot be chosen yet. */}
              <fieldset
                aria-label={about.slice(0, about.indexOf('.'))}
                disabled={sarvam && !shown.ready.sarvam}
                className="mt-1.5 grid grid-cols-2 gap-2 compact:grid-cols-1"
              >
                {voices.map(({ value, name, who }) => (
                  <Voice
                    key={value}
                    value={value}
                    name={name}
                    who={who}
                    chosen={settings.voice === value}
                    playing={speaking && tried === value}
                    disabled={!voice || !settings.voice_replies || busy}
                    onChoose={() => onEdit({ voice: value })}
                    onPlay={() => {
                      const stop = speaking && tried === value
                      setTried(stop ? null : value)
                      if (stop) onHush()
                      else onTry(value)
                    }}
                  />
                ))}
              </fieldset>
            </div>
          ))}
        </fieldset>
      </div>
      <Switch
        label="Wake word"
        about={`Say a wake word to call RT without touching the PC. The microphone then stays open, and the sound stays on this PC until RT wakes. Say “${wakeWord} on” to talk on without it, and “${wakeWord} off” when you are done.${count === 0 ? ' Add a wake word below first.' : ''}`}
        on={settings.wake_word_enabled}
        disabled={count === 0 && !settings.wake_word_enabled}
        onChange={(on) => onEdit({ wake_word_enabled: on })}
      />

      <Words
        title="Typed wake words"
        about="Use English letters, such as RT or Jarvis. For a Hindi or Gujarati word, record it below."
        label="New wake word"
        action="Add"
        words={typed}
        most={MOST_WORDS}
        locked={locked}
        onAdd={(word) => onEdit({ wake_words: [...typed, word] })}
        onRemove={(word) => onEdit({ wake_words: typed.filter((each) => each !== word) })}
      />
      <Words
        title="Recorded wake words"
        about="RT learns the sound of your own voice, so any word in any language works, short ones too. You say it three times, and sometimes once more. If a screen reader is talking, use headphones, or RT may record its voice."
        label="Name of the word to record"
        action="Record"
        words={recorded}
        locked={locked}
        disabled={!voice}
        busy={busy}
        onAdd={onRecord}
        onRemove={onDelete}
        onCancel={onStop}
      >
        <Progress recording={recording} wakeOn={settings.wake_word_enabled} meter={meter} />
      </Words>
    </section>
  )
}

interface VoiceProps {
  value: VoiceName
  name: string
  who: string
  chosen: boolean
  playing: boolean
  disabled: boolean
  onChoose: () => void
  onPlay: () => void
}

/** One voice: choose it on the left, hear it on the right. While it speaks, its button shows moving lines. */
function Voice({ value, name, who, chosen, playing, disabled, onChoose, onPlay }: VoiceProps) {
  return (
    <div className="relative">
      <Choice group="voice" checked={chosen} onChoose={onChoose}>
        {/* The play button lies on this space. It is not inside the label, so pressing it chooses nothing. */}
        <span aria-hidden className="size-10 shrink-0" />
        <span className="min-w-0 flex-1 leading-tight">
          <span className="block font-medium">{name}</span>
          <span className="block text-sm text-quiet">{who}</span>
        </span>
      </Choice>
      <button
        type="button"
        data-voice={value}
        disabled={disabled}
        onClick={onPlay}
        aria-label={playing ? `Stop ${name}` : `Hear ${name}`}
        title={playing ? 'Stop' : `Hear ${name}`}
        className={`absolute top-1/2 left-2.5 grid size-10 -translate-y-1/2 place-items-center rounded-full transition-transform hover:scale-110 active:scale-90 disabled:bg-raised disabled:bg-none disabled:text-edge disabled:hover:scale-100 ${
          playing ? 'bg-ink text-page' : 'powder'
        }`}
      >
        {playing ? (
          <span aria-hidden className="wave small-wave">
            <i />
            <i />
            <i />
            <i />
          </span>
        ) : (
          <HearIcon className="size-5" />
        )}
      </button>
    </div>
  )
}

interface WordsProps {
  title: string
  about: string
  label: string // Names the text field.
  action: string // The word on the button.
  words: string[]
  most?: number
  locked: boolean // True if the last word must stay.
  disabled?: boolean // True if nothing can be added now.
  busy?: boolean // True while recording. The button then cancels.
  onAdd: (word: string) => void
  onRemove: (word: string) => void
  onCancel?: () => void
  children?: ReactNode
}

/** A list of wake words, each with a Remove button, and a field to add one. */
function Words(props: WordsProps) {
  const { title, about, label, action, words, most, locked, disabled, busy = false, onAdd, onRemove, onCancel, children } = props
  const id = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState('')

  // Once the word is in the list, the field is free for the next one. After a failed recording the
  // name stays, so the user can simply try again.
  useEffect(() => setText((old) => (words.includes(old.trim()) ? '' : old)), [words])

  /** Add or record the word, or say why that is not possible. */
  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    if (busy) return
    const word = text.trim()
    const found = wordProblem(word, words, most)
    setProblem(found)
    if (!found) onAdd(word)
  }

  return (
    <div>
      <h4 ref={heading} tabIndex={-1} className="w-fit text-lg font-medium compact:text-base">
        {title}
      </h4>
      <p className="text-sm text-quiet">{about}</p>
      {words.length > 0 && (
        <ul aria-label={title} className="mt-2 flex flex-wrap gap-2">
          {words.map((word) => (
            <li key={word} className="flex min-w-0 items-center gap-1 rounded-full border border-seam bg-raised pl-4">
              <span lang={LANG[scriptOf(word)]} className="wrap-anywhere">
                {word}
              </span>
              <button
                type="button"
                aria-label={`Remove ${word}`}
                title="Remove"
                aria-disabled={locked}
                onClick={() => {
                  if (locked) return
                  onRemove(word)
                  heading.current!.focus() // This button disappears, and the focus must not go with it.
                }}
                className="grid size-9 shrink-0 place-items-center rounded-full hover:bg-bad/20 disabled:text-edge disabled:hover:bg-transparent aria-disabled:cursor-not-allowed aria-disabled:text-edge aria-disabled:hover:bg-transparent"
              >
                <FailedIcon className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      {locked && words.length > 0 && (
        <p className="mt-1 text-sm text-quiet">This is the only wake word. It must stay while the wake word is on.</p>
      )}
      <form onSubmit={submit} className="mt-2">
        <label htmlFor={id} className="text-sm text-quiet">
          {label}
        </label>
        <div className="mt-1 flex gap-2">
          <input
            id={id}
            type="text"
            value={text}
            onChange={(event) => {
              setText(event.target.value)
              setProblem('')
            }}
            readOnly={busy}
            disabled={disabled}
            autoComplete="off"
            aria-invalid={problem !== ''}
            aria-describedby={`${id}-problem`}
            className={FIELD}
          />
          {/* One button for both jobs, so the focus stays on it when a recording starts or ends. */}
          <button type={busy ? 'button' : 'submit'} disabled={disabled} onClick={busy ? onCancel : undefined} className={BUTTON}>
            {busy ? 'Cancel' : action}
          </button>
        </div>
        <p id={`${id}-problem`} role="alert" className="text-sm text-bad">
          {problem}
        </p>
      </form>
      {children}
    </div>
  )
}

interface ProgressProps {
  recording: Recording | null
  wakeOn: boolean
  meter: RefObject<HTMLProgressElement | null> // App.tsx moves it directly, many times a second.
}

/** Tells the user when to speak, shows that RT hears them, and says how it ended. */
function Progress({ recording, wakeOn, meter }: ProgressProps) {
  const area = useRef<HTMLDivElement>(null)
  const status = recording?.status
  // In a small window the instructions could be below the visible part.
  useEffect(() => {
    if (status) area.current!.scrollIntoView({ block: 'nearest' })
  }, [status, recording?.step])

  /** The instruction or the result, in words. */
  function words(): ReactNode {
    if (!recording) return null
    const name = <span lang={LANG[scriptOf(recording.name)]}>“{recording.name}”</span>
    switch (recording.status) {
      case 'speak':
        // Step 0 is set by the window itself, while the core loads what it needs and opens the microphone.
        if (recording.step === 0) return <p className="text-lg text-quiet">Getting ready…</p>
        return (
          <>
            <p className="text-2xl font-semibold wrap-anywhere">Say {name} now</p>
            {recording.text && <p>{recording.text}</p>}
            <p className="text-quiet">
              Time {recording.step} of {recording.steps}. Then wait for the next step.
            </p>
          </>
        )
      case 'saved':
        return (
          <p className="flex items-start gap-2 wrap-anywhere">
            <DoneIcon className="mt-0.5 size-5 shrink-0 text-good" />
            <span>
              {name} is saved. {wakeOn ? 'Say it to call RT.' : 'Turn on the wake word above to use it.'}
            </span>
          </p>
        )
      case 'failed':
        return (
          <p className="flex items-start gap-2 wrap-anywhere">
            <AlertIcon className="mt-0.5 size-5 shrink-0 text-bad" />
            {recording.text}
          </p>
        )
      case 'stopped':
        return <p>Recording cancelled. Nothing was saved.</p>
    }
  }

  return (
    <div ref={area} className={status === 'speak' ? 'mt-3 scroll-mb-3 rounded-3xl border border-warn bg-well p-5 compact:p-3' : 'mt-1'}>
      {/* Always on the page, because screen readers only announce changes inside it. */}
      <div role="status">{words()}</div>
      {recording && status === 'speak' && (
        <>
          <ol aria-hidden className="mt-3 flex gap-2">
            {Array.from({ length: recording.steps }, (_, i) => (
              <li
                key={i}
                className={`grid size-8 place-items-center rounded-full border font-semibold ${
                  i + 1 === recording.step ? 'border-warn bg-warn text-page' : 'border-edge text-quiet'
                }`}
              >
                {i + 1 < recording.step ? <DoneIcon className="size-4 text-good" /> : i + 1}
              </li>
            ))}
          </ol>
          <p aria-hidden className="mt-3 text-sm text-quiet">
            How loud RT hears you
          </p>
          <progress ref={meter} aria-hidden max={1} value={0} className="time-bar level-bar mt-1 block h-3 w-full" />
        </>
      )}
    </div>
  )
}
