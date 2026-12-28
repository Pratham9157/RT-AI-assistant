/**
 * The messages exchanged between the Python core and this window.
 *
 * This file mirrors rt/events.py, which is the definition both sides follow. Change them together.
 */

/** What RT is doing right now. The animation has a different shape for each one. */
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
  cannot?: boolean // True if RT says here that it cannot do something.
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
  reason: 'risky' | 'after_untrusted_text' | 'overheard'
  dangerous: boolean // False if it cannot lose, send, buy or start anything.
  by_click: boolean // True if a spoken yes does not count, because RT may have started a video.
  whole_task: boolean // True if a yes also covers the next clicks and typing in this window for this task.
  expires_in: number // Seconds until silence counts as "no".
}

/** The question was answered or ran out of time, so the window can remove it. */
export interface ApprovalClosed {
  type: 'approval_closed'
  id: string
  approved: boolean
}

/** RT needs to know how to go on, such as which account to use. This is never a permission. */
export interface Choice {
  type: 'choice'
  id: string
  question: string
  choices: string[] // Empty if the user should answer in their own words.
  outside_text: boolean // True if RT has read a page, file or screen, which could make it ask for a secret.
  expires_in: number // Seconds until RT gives up waiting.
}

/** The user answered or RT stopped waiting, so the window can remove the question. */
export interface ChoiceClosed {
  type: 'choice_closed'
  id: string
}

/** Whether an open conversation is on. The microphone then stays open, and every sentence is a request. */
export interface Talking {
  type: 'talking'
  on: boolean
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

/** RT's voices. rt/voice/speaker.py says which of Microsoft's voices each name means. */
export type VoiceName =
  | 'ava' | 'emma' | 'andrew' | 'brian' | 'swara' | 'madhur'
  | 'priya' | 'ritu' | 'shubh' | 'ratan' // From Sarvam, with the user's own key.

/** The user's preferences. The same fields as Settings in rt/config.py. */
export interface Settings {
  provider_order: ProviderName[] // Tried from first to last.
  claude_code_enabled: boolean
  wake_word_enabled: boolean
  wake_words: string[] // Typed ones, 1 to 40 letters each, at most 10.
  voice_replies: boolean
  voice: VoiceName // Who speaks. RT's Hindi and Gujarati grammar follows it.
  language: 'auto' | 'hi' | 'gu' | 'en'
  routines: Routine[] // At most 10.
  pictures_enabled: boolean // Whether RT may send a picture of a window to an AI. It still asks each time.
  only_ask_if_dangerous: boolean // Whether RT asks only before dangerous actions.
  start_with_windows: boolean
  colours: Colours
}

/** The sets of colours for the window. style.css defines them. */
export type Colours = 'gulal' | 'peacock' | 'moonlight'

/** Several things the user wants with one short phrase. Only the window can change these. */
export interface Routine {
  name: string // 1 to 40 letters. Saying or typing it starts the routine.
  steps: string // 1 to 400 letters, in the user's own words.
}

/** Everything the Settings screen shows. Sent when the window connects, and after every change. */
export interface SettingsShown {
  type: 'settings'
  settings: Settings
  /** Whether each AI has a saved key, is installed, or is running. Keys are never sent here. */
  ready: Record<ProviderName | 'sarvam', boolean> // For Sarvam's voices, whether a key is saved.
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
  text: string // Why it failed, or why RT asks once more, in words for the user.
}

/** One thing the user asked RT to remember. */
export interface Note {
  id: string
  text: string
}

/** Something RT says at a chosen time. */
export interface Reminder {
  id: string
  text: string
  at: string // Local time without a zone, such as "2026-12-26T15:00:00".
  repeat: 'never' | 'daily' | 'weekdays' | 'weekly'
  rang: boolean // True from the moment it rang until the user is done with it.
}

/** All notes and reminders. Sent when the window connects, and after every change. */
export interface NotebookShown {
  type: 'notebook'
  notes: Note[]
  reminders: Reminder[] // In the order of their time.
}

/** What the dials show. Sent when the window connects, and whenever one of these values changes. */
export interface PcShown {
  type: 'pc'
  volume: number | null // 0 to 100. Null on a PC without speakers.
  muted: boolean
  brightness: number | null // Null if Windows cannot change the brightness of this screen.
  battery: number | null // Null on a PC without a battery.
  charging: boolean
}

/** Every message the core can send. */
export type RtEvent =
  | StateChanged
  | Message
  | Action
  | Approval
  | ApprovalClosed
  | Choice
  | ChoiceClosed
  | Talking
  | Level
  | Provider
  | ErrorEvent
  | SettingsShown
  | Recording
  | NotebookShown
  | PcShown

// ---------- Window -> core ----------

/** The core's own limit on typed text. Longer text would be refused, so the window checks first. */
export const MAX_TEXT = 4000

/**
 * The actions that a dial or the dock can start without the AI. The core accepts only these, and
 * they pass its safety gate like every other action.
 */
export type HandTool =
  | 'set_volume'
  | 'mute'
  | 'set_brightness'
  | 'media_control'
  | 'open_app'
  | 'open_website'
  | 'take_screenshot'
  | 'lock_pc'

/** Every message the window can send, after the first one with the secret. */
export type ClientMessage =
  | { type: 'text'; text: string }
  | { type: 'answer'; id: string; approved: boolean }
  | { type: 'choose'; id: string; text: string } // Typed answers are sent as text.
  | { type: 'listen' }
  | { type: 'talk'; on: boolean } // The same as saying "RT on" and "RT off".
  | { type: 'try_voice'; voice: VoiceName }
  | { type: 'stop' }
  | { type: 'resize'; small: boolean } // The small window stays above other apps.
  | { type: 'use_pc'; tool: HandTool; args: Record<string, number | boolean | string> }
  | { type: 'open_settings' }
  | { type: 'save_settings'; settings: Settings }
  | { type: 'save_key'; provider: 'gemini' | 'groq' | 'xai' | 'sarvam'; key: string } // An empty key removes it.
  | { type: 'record_word'; name: string }
  | { type: 'delete_word'; name: string }
  | { type: 'forget_note'; id: string }
  | { type: 'remove_reminder'; id: string } // Also for "done" with one that rang.
  | { type: 'snooze_reminder'; id: string } // Rings again in 10 minutes.

// Written as a record so TypeScript reports an error if a new event type is not added here.
const KNOWN: Record<RtEvent['type'], true> = {
  state: true,
  message: true,
  action: true,
  approval: true,
  approval_closed: true,
  choice: true,
  choice_closed: true,
  talking: true,
  level: true,
  provider: true,
  error: true,
  settings: true,
  recording: true,
  notebook: true,
  pc: true,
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
