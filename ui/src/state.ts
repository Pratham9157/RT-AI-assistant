/**
 * Everything the window knows, and how each message from the core changes it.
 *
 * It is one pure function, so every rule here can be tested without a browser. Loudness is left
 * out on purpose: it changes many times a second and goes straight to the animation.
 */
import type {
  Action,
  Approval,
  Choice,
  Level,
  Message,
  NotebookShown,
  PcShown,
  Provider,
  Recording,
  Reminder,
  RtEvent,
  RtState,
  Settings,
  SettingsShown,
} from './events'
import { titleOf } from './describe'

/** `refused` means the core rejected this window's secret, so trying again cannot work. */
export type Connection = 'connecting' | 'open' | 'lost' | 'refused' | 'demo'

/**
 * One action. `ended` is added by the window: RT stopped before this action reported a result. `at` is
 * when it began, on the performance.now() clock, and `key` counts together with the keys of the lines.
 */
export type ActionCard = Omit<Action, 'status'> & { status: Action['status'] | 'ended'; at: number; key: number }

/** An open question. `deadline` is on the performance.now() clock, which cannot jump. */
export type Question = Approval & { deadline: number }

/**
 * A line of conversation, numbered so React can tell lines apart. `at` is when it came, on the
 * performance.now() clock. `typed` is true for words from this window's text box, and not for spoken ones.
 */
export type Line = Message & { key: number; at: number; typed: boolean }
/** What the user said and what RT answered. RT can also say something without being asked. */
export interface Exchange {
  key: number
  asked?: Line
  answer?: Line // Missing while RT works on it, and for good if RT was stopped.
}
/** A problem the user has not closed yet. */
export type Problem = { key: number; text: string }
/** Something for the screen reader to say. */
export type Announcement = { key: number; text: string }

/** Changes the user just made on the Settings screen, before the core has confirmed them. */
export type Edits = Partial<Settings & Pick<SettingsShown, 'recorded_words'>>

/** The screen on top of the window. `welcome` is Settings with a greeting, for a new user. */
export type Screen = 'settings' | 'welcome' | 'notebook' | null

/** The complete state of the window. */
export interface WindowState {
  connection: Connection
  retryAt: number | null // When the next connection attempt happens.
  rt: RtState
  lines: Line[]
  typed: string // The text that this window sent last, until the core shows it as a line.
  actions: ActionCard[]
  questions: Question[]
  choice: Choice | null // There is only one at a time, because the request waits for the answer.
  talking: boolean // True during an open conversation.
  problems: Problem[]
  provider: Provider | null
  settings: SettingsShown | null // Exactly what the core sent last.
  edits: Edits // Shown on top of `settings` for a moment. See settingsNow.
  recording: Recording | null // The newest news about recording a wake word.
  notebook: NotebookShown | null // All notes and reminders, exactly as the core sent them last.
  pc: PcShown | null // Volume, brightness and battery, exactly as the core sent them last.
  screen: Screen
  announcements: Announcement[]
  nextKey: number // Gives each line, action, problem and announcement its own number.
  since: number // The next number at the moment when RT was idle last. Everything from it on belongs to this request.
  calls: number // How often RT began to listen. The window comes forward by itself then.
}

/** Everything that can change the state: the core, the connection, or the user. */
export type Input =
  | { kind: 'event'; event: Exclude<RtEvent, Level>; now: number }
  | { kind: 'connection'; connection: Connection; retryAt: number | null }
  | { kind: 'typed'; text: string }
  | { kind: 'answered'; id: string }
  | { kind: 'dismiss'; key: number }
  | { kind: 'edited'; edits: Edits }
  | { kind: 'edits_over' }
  | { kind: 'screen'; screen: Screen }

/** The state before anything has happened. */
export const START: WindowState = {
  connection: 'connecting',
  retryAt: null,
  rt: 'idle',
  lines: [],
  typed: '',
  actions: [],
  questions: [],
  choice: null,
  talking: false,
  problems: [],
  provider: null,
  settings: null,
  edits: {},
  recording: null,
  notebook: null,
  pc: null,
  screen: null,
  announcements: [],
  nextKey: 1,
  since: 1,
  calls: 0,
}

// Limits, so a window left open for days does not slow down.
const MAX_LINES = 200
const MAX_ACTIONS = 60
const MAX_PROBLEMS = 3
const MAX_ANNOUNCEMENTS = 5

/** Status words shown on cards and read aloud, so status never depends on colour. */
export const STATUS_WORDS: Record<ActionCard['status'], string> = {
  running: 'Running',
  done: 'Done',
  failed: 'Failed',
  denied: 'Not allowed',
  ended: 'No result',
}

/**
 * What the Settings screen shows: what the core saved, plus changes that are still on their way.
 *
 * Why: a save always carries all settings. If two controls are changed quickly, the second save
 * must already contain the first change, although the core has not answered yet.
 */
export function settingsNow({ settings, edits }: WindowState): SettingsShown | null {
  if (!settings) return null
  const { recorded_words = settings.recorded_words, ...changes } = edits
  return { ...settings, recorded_words, settings: { ...settings.settings, ...changes } }
}

/** The reminders that rang and wait until the user puts them away, the oldest one first. */
export function ringingOf({ notebook }: Pick<WindowState, 'notebook'>): Reminder[] {
  return notebook?.reminders.filter((each) => each.rang) ?? []
}

/** The newest action of the present request, or null if RT has not begun one. */
export function newestAction({ actions, since }: Pick<WindowState, 'actions' | 'since'>): ActionCard | null {
  const newest = actions.at(-1)
  return newest && newest.key >= since ? newest : null
}

/** Put the lines together in pairs: what was asked, and the answer to it. */
export function exchangesOf(lines: Line[]): Exchange[] {
  const all: Exchange[] = []
  for (const line of lines) {
    const last = all.at(-1)
    if (line.role === 'user') all.push({ key: line.key, asked: line })
    else if (last?.asked && !last.answer) last.answer = line
    else all.push({ key: line.key, answer: line })
  }
  return all
}

/** Add something for the screen reader to say. */
function announce(state: WindowState, text: string): WindowState {
  return {
    ...state,
    announcements: [...state.announcements, { key: state.nextKey, text }].slice(-MAX_ANNOUNCEMENTS),
    nextKey: state.nextKey + 1,
  }
}

/** Mark unfinished actions as ended, because no more news about them will come. */
function endRunning(actions: ActionCard[]): ActionCard[] {
  return actions.map((a) => (a.status === 'running' ? { ...a, status: 'ended' } : a))
}

/** Work out the window's next state from one input. */
export function reduce(state: WindowState, input: Input): WindowState {
  switch (input.kind) {
    case 'connection': {
      // While retrying, keep saying "lost". Otherwise the notice would blink at every attempt.
      const retrying = input.connection === 'connecting' && state.connection === 'lost'
      const connection = retrying ? 'lost' : input.connection
      const next = { ...state, connection, retryAt: input.retryAt }
      if (input.connection === 'open' || input.connection === 'demo') return next
      // Without the core, a question cannot be answered and an action's result cannot arrive.
      const cut = {
        ...next,
        rt: 'idle' as const,
        questions: [],
        choice: null,
        talking: false,
        actions: endRunning(state.actions),
        edits: {},
        recording: null,
      }
      // Announce the loss once, not on every failed retry.
      return state.connection === 'open' ? announce(cut, 'Disconnected from RT.') : cut
    }
    case 'typed':
      return { ...state, typed: input.text }
    case 'answered':
      // Hide the question at once. The action card then shows what the core really did.
      return { ...state, questions: state.questions.filter((q) => q.id !== input.id) }
    case 'dismiss':
      return { ...state, problems: state.problems.filter((p) => p.key !== input.key) }
    case 'edited':
      return { ...state, edits: { ...state.edits, ...input.edits } }
    case 'edits_over':
      return { ...state, edits: {} }
    case 'screen':
      // The result of an older recording is no longer news.
      return { ...state, screen: input.screen, recording: null }
    case 'event':
      return applyEvent(state, input.event, input.now)
  }
}

/** Apply one message from the core. */
function applyEvent(state: WindowState, event: Exclude<RtEvent, Level>, now: number): WindowState {
  switch (event.type) {
    case 'state': {
      // A new request begins when RT stops being idle. What the user did by hand before that is not its result.
      const next = { ...state, rt: event.state, since: state.rt === 'idle' ? state.nextKey : state.since }
      // The core reports how each action ended, but that message can get lost while the window
      // reconnects. Idle means nothing is running, so no card may keep spinning.
      if (event.state === 'idle') return { ...next, actions: endRunning(state.actions), since: state.nextKey }
      // Always say when the microphone is on, because that matters for privacy.
      // Not in an open conversation, where the user knows it, and RT could hear the screen reader.
      if (event.state !== 'listening' || state.rt === 'listening' || state.talking) return next
      return announce({ ...next, calls: state.calls + 1 }, 'Listening')
    }
    case 'message': {
      const typed = event.role === 'user' && event.text === state.typed
      const lines = [...state.lines, { ...event, key: state.nextKey, at: now, typed }].slice(-MAX_LINES)
      const next = { ...state, lines, typed: typed ? '' : state.typed, nextKey: state.nextKey + 1 }
      return event.role === 'rt' ? announce(next, event.text) : next
    }
    case 'action': {
      const known = state.actions.some((a) => a.id === event.id)
      const actions = known
        ? state.actions.map((a) => (a.id === event.id ? { ...a, ...event } : a))
        : [...state.actions, { ...event, at: now, key: state.nextKey }].slice(-MAX_ACTIONS)
      const next = { ...state, actions, nextKey: state.nextKey + 1 }
      if (event.status === 'running') return next
      return announce(next, `${titleOf(event.tool, event.args)}: ${STATUS_WORDS[event.status]}`)
    }
    case 'approval': {
      // The same question sent twice must not appear twice.
      if (state.questions.some((q) => q.id === event.id)) return state
      const question = { ...event, deadline: now + event.expires_in * 1000 }
      return { ...state, questions: [...state.questions, question] }
    }
    case 'approval_closed':
      return { ...state, questions: state.questions.filter((q) => q.id !== event.id) }
    case 'choice':
      return announce({ ...state, choice: event }, [event.question, ...event.choices.map((each, i) => `${i + 1}: ${each}`)].join(' '))
    case 'choice_closed':
      return state.choice?.id === event.id ? { ...state, choice: null } : state
    case 'talking':
      if (event.on === state.talking) return state
      return announce({ ...state, talking: event.on }, event.on ? 'Conversation on. RT hears everything.' : 'Conversation off.')
    case 'provider':
      return { ...state, provider: event }
    case 'settings': {
      // Greet a new user once. Later messages must not open the screen again after it was closed.
      const greet = state.settings === null && event.first_run
      return { ...state, settings: event, screen: greet ? 'welcome' : state.screen }
    }
    case 'recording':
      return { ...state, recording: event }
    case 'pc':
      return { ...state, pc: event }
    case 'notebook': {
      // The core sends the whole list after every change and every reconnect. Only a reminder that did
      // not ring here before is news. The same one can ring again later, and then its time is different.
      const before = ringingOf(state)
      const news = ringingOf({ notebook: event }).filter((now) => !before.some((old) => old.id === now.id && old.at === now.at))
      return news.reduce<WindowState>((next, each) => announce(next, `Reminder: ${each.text}`), { ...state, notebook: event })
    }
    case 'error': {
      // A repeated problem moves to the end instead of appearing twice. Its new key also makes the
      // screen reader say it again.
      const others = state.problems.filter((p) => p.text !== event.text)
      const problems = [...others, { key: state.nextKey, text: event.text }].slice(-MAX_PROBLEMS)
      return { ...state, problems, nextKey: state.nextKey + 1 }
    }
  }
}
