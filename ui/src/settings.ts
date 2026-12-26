/**
 * The rules behind the settings: which AI is used, and which wake words and routines are allowed.
 *
 * They are kept apart from the page, so each rule can be read and tested on its own.
 */
import type { ProviderName, Routine, SettingsShown } from './events'

/** The names people know the AIs by. */
export const PROVIDER_NAMES: Record<ProviderName, string> = {
  claude_code: 'Claude Code',
  gemini: 'Gemini',
  groq: 'Groq',
  xai: 'Grok (xAI)',
  ollama: 'Ollama',
}

/** Whether RT will really use this AI. Claude Code must also be turned on by the user. */
export function isUsable({ ready, settings }: SettingsShown, name: ProviderName): boolean {
  return ready[name] && (name !== 'claude_code' || settings.claude_code_enabled)
}

/** The same order with one AI moved up (-1) or down (1). At either end nothing changes. */
export function moved(order: ProviderName[], name: ProviderName, by: -1 | 1): ProviderName[] {
  const from = order.indexOf(name)
  const other = order[from + by]
  return other ? order.map((each) => (each === name ? other : each === other ? name : each)) : order
}

// The core's own limits, in rt/config.py. It would refuse more, so the window checks first.
export const MOST_WORDS = 10
export const MOST_ROUTINES = 10
const MOST_LETTERS = 40 // Of a wake word or the name of a routine.
const MOST_STEPS = 400 // The letters of a routine's steps.

/** Count by character, as the core does. An emoji is one, although JavaScript stores it as two. */
const lettersOf = (text: string) => [...text].length

/** Capital letters make no difference when speaking, so "rt" and "RT" are the same. */
export const sameWords = (one: string, other: string) => one.trim().normalize().toLowerCase() === other.trim().normalize().toLowerCase()

/** Say why a wake word cannot be added, or return '' if it can. */
export function wordProblem(word: string, others: string[], most = Infinity): string {
  const letters = lettersOf(word)
  if (letters === 0) return 'Type a word first.'
  if (letters > MOST_LETTERS) return `Too long: ${letters} of ${MOST_LETTERS} characters.`
  if (others.some((other) => sameWords(other, word))) return `“${word}” is already in this list.`
  if (others.length >= most) return `This list is full. It can hold ${most} words, so remove one first.`
  return ''
}

// Characters that nobody can see. A text copied from a website could hide an order for the AI in them.
// The same rule as one_line in rt/config.py, which would refuse the routine without a clear reason.
const UNSEEN =
  /(?![\n \u200c\u200d])[\p{C}\p{Z}]|[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\uffa0\ufe00-\ufe0e\u{e0100}-\u{e01ef}]|[\u200c\u200d\ufe0f]{3}/u

/** Say why a routine cannot be saved beside the others, or return '' if it can. */
export function routineProblem({ name, steps }: Routine, others: Routine[]): string {
  if (!name) return 'Give the routine a name first.'
  if (lettersOf(name) > MOST_LETTERS) return `The name is too long: ${lettersOf(name)} of ${MOST_LETTERS} characters.`
  if (others.some((other) => sameWords(other.name, name))) return `There is already a routine called “${name}”.`
  if (!steps) return 'Write what RT should do.'
  if (lettersOf(steps) > MOST_STEPS) return `The steps are too long: ${lettersOf(steps)} of ${MOST_STEPS} characters.`
  if (UNSEEN.test(name + steps)) return 'There is a hidden character in these words. Please type them instead of pasting.'
  return ''
}
