/**
 * The rules behind the Settings screen: which AI is used, and which wake words are allowed.
 *
 * They are kept apart from the page, so each rule can be read and tested on its own.
 */
import type { ProviderName, SettingsShown } from './events'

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
const MOST_LETTERS = 40

/** Say why a wake word cannot be added, or return '' if it can. */
export function wordProblem(word: string, others: string[], most = Infinity): string {
  const letters = [...word].length // Counted by character, as the core does.
  /** Capital letters make no difference when speaking, so "rt" and "RT" are the same word. */
  const plain = (text: string) => text.normalize().toLowerCase()
  if (letters === 0) return 'Type a word first.'
  if (letters > MOST_LETTERS) return `Too long: ${letters} of ${MOST_LETTERS} characters.`
  if (others.some((other) => plain(other) === plain(word))) return `“${word}” is already in this list.`
  if (others.length >= most) return `This list is full. It can hold ${most} words, so remove one first.`
  return ''
}
