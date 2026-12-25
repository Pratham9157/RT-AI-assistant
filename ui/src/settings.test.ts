/** Tests for the rules behind the Settings screen. */
import { expect, test } from 'vitest'
import type { ProviderName } from './events'
import { MOST_WORDS, moved, routineProblem, wordProblem } from './settings'

test('moving an AI swaps it with its neighbour, and nothing falls off either end', () => {
  const order: ProviderName[] = ['claude_code', 'gemini', 'groq']
  expect(moved(order, 'groq', -1)).toEqual(['claude_code', 'groq', 'gemini'])
  expect(moved(order, 'claude_code', 1)).toEqual(['gemini', 'claude_code', 'groq'])
  expect(moved(order, 'claude_code', -1)).toBe(order)
  expect(moved(order, 'groq', 1)).toBe(order)
})

test('a wake word has 1 to 40 characters, counted the way the core counts them', () => {
  expect(wordProblem('', [])).toContain('Type a word')
  expect(wordProblem('x'.repeat(40), [])).toBe('')
  expect(wordProblem('😀'.repeat(40), [])).toBe('') // Each of these is two units in JavaScript.
  expect(wordProblem('x'.repeat(41), [])).toContain('41 of 40')
})

test('a wake word cannot be added twice or to a full list', () => {
  expect(wordProblem('rt', ['RT'])).toContain('already')
  // The same letter "é", written once as one character and once as two.
  expect(wordProblem('cafe\u0301', ['caf\u00e9'])).toContain('already')
  expect(wordProblem('દોસ્ત', ['RT'])).toBe('')
  const full = Array.from({ length: MOST_WORDS }, (_, i) => `word ${i}`)
  expect(wordProblem('one more', full, MOST_WORDS)).toContain('full')
  expect(wordProblem('one more', full.slice(1), MOST_WORDS)).toBe('')
})

test('a routine needs a new name of up to 40 characters and steps of up to 400', () => {
  const night = { name: 'Good night', steps: 'Lock the PC' }
  expect(routineProblem(night, [])).toBe('')
  expect(routineProblem({ name: '', steps: 'Lock the PC' }, [])).toContain('name first')
  expect(routineProblem({ name: 'x', steps: '' }, [])).toContain('what RT should do')
  expect(routineProblem({ ...night, name: 'GOOD night' }, [night])).toContain('already')
  expect(routineProblem({ name: '😀'.repeat(40), steps: '😀'.repeat(400) }, [])).toBe('')
  expect(routineProblem({ ...night, name: 'x'.repeat(41) }, [])).toContain('41 of 40')
  expect(routineProblem({ ...night, steps: 'x'.repeat(401) }, [])).toContain('401 of 400')
  // A text copied from a website can hide an order. The same letters as in tests/test_config.py.
  for (const hidden of ['\u202e', '\u200b', '\u{e0041}', '\u3164', '\u2800', '\u{e0101}', '\ufe00', '\u200d'.repeat(3), '\u2028', '\t']) {
    expect(routineProblem({ ...night, steps: `Lock\nthe${hidden}PC` }, [])).toContain('hidden character')
  }
  for (const text of ['શુભ રાત્રી', 'क्\u200dष and रा\u200cम', 'Love \u2764\ufe0f\u200d\u{1f525}', 'C++ (10 %)']) {
    expect(routineProblem({ name: text, steps: `${text}\n${text}` }, [])).toBe('')
  }
})
