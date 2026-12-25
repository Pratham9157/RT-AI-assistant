/**
 * Small helpers for text in three scripts: which script it is, what might be hiding in it, and how
 * to cut a reply into short phrases for the orb.
 */

export type Script = 'deva' | 'gujr' | 'latn'

/** Language codes for screen readers, so Hindi and Gujarati are read with the right voice. */
export const LANG: Record<Script, string> = { deva: 'hi', gujr: 'gu', latn: 'en' }

/**
 * Decide which script a text is mainly in.
 *
 * Any Hindi or Gujarati letters win over Latin ones, because "Chrome ખોલો" is a Gujarati sentence
 * even though most of its letters are Latin.
 */
export function scriptOf(text: string): Script {
  const deva = text.match(/\p{Script=Devanagari}/gu)?.length ?? 0
  const gujr = text.match(/\p{Script=Gujarati}/gu)?.length ?? 0
  if (deva === 0 && gujr === 0) return 'latn'
  return deva > gujr ? 'deva' : 'gujr'
}

/** A piece of text. `hidden` pieces stand for characters that would normally be invisible. */
export interface Piece {
  text: string
  hidden: boolean
}

// Characters that can hide or disguise text: control codes, text-direction switches, invisible
// spaces and fillers, and tag characters. The joiners U+200C and U+200D are listed too, but only
// when no Hindi or Gujarati letter or sign comes before them, because those scripts need them.
// Spaces are marked at the ends and when repeated, since they could push text out of view.
const HIDDEN =
  /[\p{Cc}\p{Zl}\p{Zp}\p{Co}\p{Cn}\p{Cs}]|(?![\u200c\u200d])[\p{Cf}\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\uffa0\ufe00-\ufe0f\u{e0100}-\u{e01ef}]|(?<![\p{Script=Devanagari}\p{Script=Gujarati}])[\u200c\u200d]|(?! )\p{Zs}|^ | (?= )| $/gu

/**
 * Split text so that nothing in it is invisible.
 *
 * Why: before the user approves an action they must see exactly what will happen. For example, a
 * text-direction switch can make "gnp.exe" look like "exe.png".
 */
export function reveal(text: string): Piece[] {
  const pieces: Piece[] = []
  let end = 0
  for (const match of text.matchAll(HIDDEN)) {
    if (match.index > end) pieces.push({ text: text.slice(end, match.index), hidden: false })
    pieces.push({ text: nameOf(match[0]), hidden: true })
    // Keep real line breaks after their marker, so long scripts stay readable.
    if (match[0] === '\n') pieces.push({ text: '\n', hidden: false })
    end = match.index + match[0].length
  }
  if (end < text.length) pieces.push({ text: text.slice(end), hidden: false })
  return pieces
}

/** Give an invisible character a visible mark: a common symbol if there is one, or its code. */
function nameOf(char: string): string {
  if (char === ' ') return '␣'
  if (char === '\n') return '↵'
  if (char === '\t') return '⇥'
  return `[U+${char.codePointAt(0)!.toString(16).toUpperCase().padStart(4, '0')}]`
}

/**
 * Cut a message into short phrases that the orb can form one after another.
 *
 * It only breaks between words, so joined Hindi and Gujarati letters are never split.
 */
export function phrasesOf(text: string, longest = 28): string[] {
  const phrases: string[] = []
  let current = ''
  for (const word of text.split(/\s+/).filter(Boolean)) {
    if (current && current.length + word.length + 1 > longest) {
      phrases.push(current)
      current = ''
    }
    current = current ? `${current} ${word}` : word
    // Pause where a speaker would: after a sentence or a comma. "।" ends a Hindi sentence.
    if (/[.,!?;:।॥]$/.test(word)) {
      phrases.push(current)
      current = ''
    }
  }
  if (current) phrases.push(current)
  return phrases
}
