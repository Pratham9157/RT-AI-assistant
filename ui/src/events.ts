/**
 * The messages exchanged between the Python core and this window.
 *
 * This file mirrors rt/events.py, which is the definition both sides follow. Change them together.
 */

/** What RT is doing right now. The orb has a different look for each one. */
export type RtState = 'idle' | 'listening' | 'thinking' | 'acting' | 'asking' | 'speaking'

/** Arguments of an action, exactly as the core sent them. */
export type Args = Record<string, unknown>

// ---------- Core -> window ----------

/** RT started doing something different. */
export interface StateChanged {
  type: 'state'
  state: RtState
}

/** A line of conversation, from the user or from RT. */
export interface Message {
  type: 'message'
  role: 'user' | 'rt'
  text: string
}

/** Progress of one action. The same id is sent again each time its status changes. */
export interface Action {
  type: 'action'
  id: string
  tool: string
  args: Args
  status: 'running' | 'done' | 'failed' | 'denied'
  result: string
}

/** RT needs a yes or no. The tool and args must be shown exactly as given. */
export interface Approval {
  type: 'approval'
  id: string
  tool: string
  args: Args
  reason: 'risky' | 'after_untrusted_text'
  expires_in: number // Seconds until silence counts as "no".
}

/** The question was answered or ran out of time, so the window can remove it. */
export interface ApprovalClosed {
  type: 'approval_closed'
  id: string
  approved: boolean
}

/** Loudness of the microphone or RT's voice, from 0 to 1. */
export interface Level {
  type: 'level'
  value: number
}

/** Which AI is answering, and why RT switched if it did. */
export interface Provider {
  type: 'provider'
  name: string
  note: string
}

/** Something went wrong that the user should know about. */
export interface ErrorEvent {
  type: 'error'
  text: string
}

/** The AI providers, in the names the core uses. */
export type ProviderName = 'claude_code' | 'gemini' | 'groq' | 'xai' | 'ollama'

/** The user's preferences. The same fields as Settings in rt/config.py. */
export interface Settings {
  provider_order: ProviderName[] // Tried from first to last.
  claude_code_enabled: boolean
  wake_word_enabled: boolean
  wake_words: string[] // Typed ones, 1 to 40 letters each, at most 10.
  voice_replies: boolean
  voice: 'female' | 'male' // Which one speaks, in every language.
  language: 'auto' | 'hi' | 'gu' | 'en'
}

/** Everything the Settings screen shows. Sent when the window connects, and after every change. */
export interface SettingsShown {
  type: 'settings'
  settings: Settings
  /** Whether each AI has a saved key, is installed, or is running. Keys are never sent here. */
  ready: Record<ProviderName, boolean>
  recorded_words: string[]
  voice: boolean // False if RT was started without voice, so nothing can be recorded.
  first_run: boolean // True until settings are saved for the first time.
}

/** Progress of recording a wake word. RT needs to hear it several times. */
export interface Recording {
  type: 'recording'
  name: string
  status: 'speak' | 'saved' | 'failed' | 'stopped' // "speak" means: say the word now.
  step: number // Which repetition RT is waiting for, starting at 1.
  steps: number
  text: string // Why it failed, in words for the user.
}

/** Every message the core can send. */
export type RtEvent =
  | StateChanged
  | Message
  | Action
  | Approval
  | ApprovalClosed
  | Level
  | Provider
  | ErrorEvent
  | SettingsShown
  | Recording

// ---------- Window -> core ----------

/** The core's own limit on typed text. Longer text would be refused, so the window checks first. */
export const MAX_TEXT = 4000

/** Every message the window can send, after the first one with the secret. */
export type ClientMessage =
  | { type: 'text'; text: string }
  | { type: 'answer'; id: string; approved: boolean }
  | { type: 'listen' }
  | { type: 'stop' }
  | { type: 'resize'; small: boolean } // The small window stays above other apps.
  | { type: 'open_settings' }
  | { type: 'save_settings'; settings: Settings }
  | { type: 'save_key'; provider: 'gemini' | 'groq' | 'xai'; key: string } // An empty key removes it.
  | { type: 'record_word'; name: string }
  | { type: 'delete_word'; name: string }

// Written as a record so TypeScript reports an error if a new event type is not added here.
const KNOWN: Record<RtEvent['type'], true> = {
  state: true,
  message: true,
  action: true,
  approval: true,
  approval_closed: true,
  level: true,
  provider: true,
  error: true,
  settings: true,
  recording: true,
}

/**
 * Turn raw text from the core into an event.
 *
 * Returns null for anything unknown, so a newer core cannot crash an older window. The shape of
 * known events is trusted, because only RT's own core can hold this connection.
 */
export function parseEvent(raw: string): RtEvent | null {
  try {
    const data: unknown = JSON.parse(raw)
    const known = typeof data === 'object' && data !== null && 'type' in data && Object.hasOwn(KNOWN, String(data.type))
    return known ? (data as RtEvent) : null
  } catch {
    return null
  }
}
