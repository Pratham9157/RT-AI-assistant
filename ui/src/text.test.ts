/** Tests for text handling: finding hidden characters, detecting scripts, and splitting phrases. */
import { expect, test } from 'vitest'
import { titleOf } from './describe'
import { phrasesOf, reveal, scriptOf } from './text'

/** Join the pieces back together, with hidden ones in angle brackets. */
const shown = (text: string) => reveal(text).map((p) => (p.hidden ? `<${p.text}>` : p.text)).join('')

test('characters that could disguise an argument are marked', () => {
  // A text-direction switch, which makes "gnp.exe" look like "exe.png".
  expect(shown('photo\u202Egnp.exe')).toBe('photo<[U+202E]>gnp.exe')
  expect(shown('a\u200Bb\u00A0c\u00ADd\uFEFF')).toBe('a<[U+200B]>b<[U+00A0]>c<[U+00AD]>d<[U+FEFF]>')
  expect(shown('safe\u{E0041}')).toBe('safe<[U+E0041]>') // An invisible "tag" letter.
  expect(shown('a\u3164b\uFE0Fc\u2800')).toBe('a<[U+3164]>b<[U+FE0F]>c<[U+2800]>') // Blank fillers.
  expect(shown('a\u200Db')).toBe('a<[U+200D]>b')
  expect(shown('del x\rdir\t\x1b')).toBe('del x<[U+000D]>dir<⇥><[U+001B]>')
})

test('spaces and line breaks that could push text out of view are marked', () => {
  expect(shown('one two')).toBe('one two')
  expect(shown(' a   b ')).toBe('<␣>a<␣><␣> b<␣>')
  expect(shown('a\n\nb')).toBe('a<↵>\n<↵>\nb')
})

test('ordinary Hindi and Gujarati text is not marked', () => {
  for (const text of ['ક્રોમ ખોલો', 'क्षत्रिय ज्ञान', 'क्\u200Dष', 'શ્રી ર્\u200Dક', 'पढ़ो।', 'C:\\રિપોર્ટ 😀.docx']) {
    expect(shown(text)).toBe(text)
  }
})

test('the main script is found, also in mixed sentences', () => {
  expect(scriptOf('Chrome ખોલો')).toBe('gujr')
  expect(scriptOf('Chrome खोलो')).toBe('deva')
  expect(scriptOf('Open Chrome')).toBe('latn')
  expect(scriptOf('42')).toBe('latn')
})

test('phrases break between words and after sentences', () => {
  expect(phrasesOf('हो गया। पुरानी रिपोर्ट अब रीसायकल बिन में है।')).toEqual([
    'हो गया।',
    'पुरानी रिपोर्ट अब रीसायकल',
    'बिन में है।',
  ])
  expect(phrasesOf('   ')).toEqual([])
})

test('actions get plain titles, and unknown ones still make sense', () => {
  expect(titleOf('open_app', { name: 'chrome' })).toBe('Opening Chrome')
  expect(titleOf('delete_file', { path: 'C:\\Users\\A\\રિપોર્ટ.docx' })).toBe('Moving રિપોર્ટ.docx to the Recycle Bin')
  expect(titleOf('read_web_page', { url: 'https://www.example.com/a' })).toBe('Reading example.com/a')
  expect(titleOf('power', { action: 'shut_down' })).toBe('Power: shut down')
  expect(titleOf('click', { window: 'Notepad', control: 'Save' })).toBe('Clicking Save in Notepad')
  expect(titleOf('read_screen', { window: '' })).toBe('Read screen') // The window used last has no name.
  expect(titleOf('mute', { on: false })).toBe('Turning mute off')
  // For a repeating reminder the difference matters: the first one rings again, the second never.
  expect(titleOf('reminder_done', { text: 'Tablets' })).toBe('Putting away the reminder: Tablets')
  expect(titleOf('remove_reminder', { text: 'Tablets' })).toBe('Deleting the reminder for good: Tablets')
  expect(titleOf('water_plants', { litres: 2 })).toBe('Water plants: 2')
  expect(titleOf('water_plants', {})).toBe('Water plants')
  expect(titleOf('open_app', {})).toBe('Open app') // An argument is missing.
  expect(titleOf('constructor', {})).toBe('Constructor') // Not a built-in JavaScript name.
  expect(titleOf('search_web', { query: 'x'.repeat(60) })).toBe(`Searching the web for ${'x'.repeat(40)}…`)
})
