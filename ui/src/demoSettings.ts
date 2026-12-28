/**
 * The pretend core behind the Settings screen in demo mode. It answers with the same messages as
 * rt/preferences.py, after a short delay like a real one.
 *
 * Nothing is saved. A key typed here is dropped at once: only "there is a key" is remembered.
 */
import type { ClientMessage, Recording, RtEvent, SettingsShown } from './events'

const STEPS = 3

/** Make the pretend core. `kind` is the word after ?demo= in the address, see main.tsx. */
export function pretendSettings(send: (event: RtEvent) => void, kind: string) {
  const newUser = kind === 'first-run'
  let take = 0 // Goes up when a recording ends, so an older one notices that it is over.
  let recording: string | null = null
  let shown: SettingsShown = {
    type: 'settings',
    settings: {
      provider_order: ['claude_code', 'gemini', 'groq', 'xai', 'ollama'],
      claude_code_enabled: !newUser,
      wake_word_enabled: false,
      wake_words: ['RT'],
      voice_replies: true,
      voice: 'ava',
      language: 'auto',
      routines: newUser
        ? []
        : [
            { name: 'Good night', steps: 'Pause the music, set the volume to 20 and lock the PC' },
            { name: 'કામ શરૂ', steps: 'ક્રોમમાં મારો ઈમેલ ખોલો અને વોલ્યુમ બંધ કરો' },
          ],
      pictures_enabled: false,
      only_ask_if_dangerous: false,
      start_with_windows: false,
      colours: 'gulal',
    },
    ready: { claude_code: true, gemini: !newUser, groq: false, xai: false, ollama: false, sarvam: false },
    recorded_words: newUser ? [] : ['દોસ્ત'],
    voice: kind !== 'no-voice',
    first_run: newUser,
  }

  /** Remember a change and answer with everything, a moment later. */
  function show(changes: Partial<SettingsShown> = {}): void {
    const answer = (shown = { ...shown, ...changes })
    setTimeout(() => send(answer), 150)
  }

  /** End the recording and say how it went. */
  function finish(name: string, status: Recording['status'], text = ''): void {
    take++
    recording = null
    send({ type: 'level', value: 0 })
    send({ type: 'state', state: 'idle' })
    send({ type: 'recording', name, status, step: 0, steps: 0, text })
  }

  /**
   * Pretend to hear a word three times. The name "fail" shows what a failed recording looks like,
   * and "again" shows RT asking once more.
   */
  async function record(name: string): Promise<void> {
    const mine = ++take
    recording = name
    /** Wait, and return false if the recording was cancelled in the meantime. */
    const wait = async (ms: number) => {
      await new Promise((resolve) => setTimeout(resolve, ms))
      return mine === take
    }
    if (!(await wait(500))) return
    send({ type: 'state', state: 'listening' })
    for (let step = 1; step <= (name === 'again' ? STEPS + 1 : STEPS); step++) {
      const text = step > STEPS ? 'One recording sounded different from the others, so once more, please.' : ''
      send({ type: 'recording', name, status: 'speak', step, steps: Math.max(step, STEPS), text })
      // Silence, then one spoken word that gets louder and quieter again.
      for (let t = 0; t < 1; t += 0.025) {
        send({ type: 'level', value: t < 0.4 ? 0.04 : 0.9 * Math.sin(((t - 0.4) / 0.6) * Math.PI) })
        if (!(await wait(50))) return
      }
      if (name === 'fail') return finish(name, 'failed', 'RT did not hear anything. Please check the microphone and try again.')
    }
    finish(name, 'saved')
    show({ recorded_words: [...shown.recorded_words, name] })
  }

  return {
    show,
    /** True while the demo's story must wait. */
    busy: () => recording !== null || shown.first_run,
    /** Answer a message from the Settings screen. Returns false if it belongs to the story. */
    handle(message: ClientMessage): boolean {
      switch (message.type) {
        case 'open_settings':
          show()
          return true
        case 'save_settings':
          show({ settings: message.settings, first_run: false })
          return true
        case 'save_key':
          show({ ready: { ...shown.ready, [message.provider]: message.key !== '' } })
          return true
        case 'record_word':
          void record(message.name)
          return true
        case 'delete_word':
          show({ recorded_words: shown.recorded_words.filter((name) => name !== message.name) })
          return true
        case 'stop':
          if (recording === null) return false
          finish(recording, 'stopped')
          return true
        default:
          return false
      }
    },
  }
}
