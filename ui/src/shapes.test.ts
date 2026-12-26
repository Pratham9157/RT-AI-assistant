/** Tests for which picture the grains form. */
import { expect, test } from 'vitest'
import { DRAWINGS, drawingOf, shapeOf, spotOf } from './shapes'
import type { ActionCard } from './state'

const nothing = { look: 'idle', newest: null, cannot: false, screen: null } as const
const action = (tool: string, args = {}, status: ActionCard['status'] = 'done'): ActionCard => ({
  type: 'action', id: 'a', tool, args, status, result: '', at: 0, key: 1,
})

test('while an action runs, its picture is shown, and afterwards what it did', () => {
  expect(shapeOf({ ...nothing, look: 'acting', newest: action('set_volume', { percent: 40 }, 'running') })).toBe('icon:speaker')
  const said = (newest: ActionCard) => shapeOf({ ...nothing, look: 'speaking', newest })
  expect(said(action('set_volume', { percent: 40 }))).toBe('text:40%')
  expect(said(action('set_reminder', { at: '2026-12-26T18:00:00' }))).toBe('text:18:00')
  expect(said(action('set_reminder', { at: '', in_minutes: 2 }))).toBe('icon:check')
  expect(said(action('mute', { on: false }))).toBe('icon:speaker')
  expect(said(action('open_app', { name: 'chrome' }, 'failed'))).toBe('icon:cross')
  expect(said(action('delete_file', {}, 'denied'))).toBe('icon:no')
})

test('a question and a recorded word come before everything else', () => {
  expect(shapeOf({ ...nothing, look: 'asking', asked: 'delete_file', newest: action('open_app') })).toBe('icon:bin')
  expect(shapeOf({ ...nothing, look: 'listening', word: 'દોસ્ત' })).toBe('text:દોસ્ત')
})

test('RT shows that it cannot do something, and the time of a reminder', () => {
  expect(shapeOf({ ...nothing, look: 'speaking', cannot: true })).toBe('icon:no')
  expect(shapeOf({ ...nothing, look: 'ringing', time: '15:00' })).toBe('text:15:00')
  expect(shapeOf({ ...nothing, look: 'speaking', time: '15:00' })).toBe('text:15:00')
})

test('at rest, only an open screen has a picture', () => {
  expect(shapeOf(nothing)).toBe('')
  expect(shapeOf({ ...nothing, screen: 'settings' })).toBe('icon:gear')
  expect(shapeOf({ ...nothing, screen: 'notebook', look: 'listening' })).toBe('')
})

test('an unknown action has a picture and a place too', () => {
  expect(drawingOf('water_plants')).toBe('bolt')
  expect(drawingOf('constructor')).toBe('bolt') // Not a built-in JavaScript name.
  expect([spotOf('water_plants'), spotOf('set_brightness'), spotOf('list_reminders')]).toEqual(['did', 'light', 'reminders'])
})

test('every separate line of a drawing starts with a capital M, which orb/points.ts relies on', () => {
  for (const [name, lines] of Object.entries(DRAWINGS)) {
    expect(lines.startsWith('M'), name).toBe(true)
    // A small m would continue from the line before it, so the line would be lost.
    expect(lines.includes('m'), name).toBe(false)
  }
})
