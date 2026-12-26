/** Tests for the times of reminders in words. */
import { expect, test } from 'vitest'
import type { Reminder } from './events'
import { isMissed, isSoon, repeatOf, secondsTo, whenOf } from './time'

const now = new Date('2026-12-26T14:30:00')
const reminder: Reminder = { id: 'r', text: 'Tea', at: '2026-12-26T14:28:00', repeat: 'never', rang: true }

test('near days have names, and all others a date', () => {
  expect(whenOf('2026-12-26T23:59:00', now)).toBe('Today, 23:59')
  expect(whenOf('2026-12-27T00:00:00', now)).toBe('Tomorrow, 00:00')
  expect(whenOf('2026-12-25T15:00:00', now)).toBe('Yesterday, 15:00')
  // Whether a comma follows the weekday depends on the version of the browser.
  expect(whenOf('2026-12-28T15:00:00', now)).toMatch(/^Monday,? 28 December, 15:00$/)
  expect(whenOf('2027-01-04T09:05:00', now)).toMatch(/^Monday,? 4 January 2027, 09:05$/)
})

test('a reminder counts as missed after a few minutes', () => {
  expect(isMissed(reminder, now)).toBe(false)
  expect(isMissed({ ...reminder, at: '2026-12-26T14:20:00' }, now)).toBe(true)
})

test('a reminder is a timer in its last hour, and never counts below zero', () => {
  const soon = { ...reminder, rang: false }
  expect(secondsTo('2026-12-26T14:30:10', now)).toBe(10)
  expect(secondsTo('2026-12-26T14:29:00', now)).toBe(0)
  expect(isSoon({ ...soon, at: '2026-12-26T15:29:59' }, now)).toBe(true)
  expect(isSoon({ ...soon, at: '2026-12-26T15:30:00' }, now)).toBe(false)
  expect(isSoon({ ...soon, at: '2026-12-26T14:30:10', rang: true }, now)).toBe(false)
})

test('a repeating reminder says on which days', () => {
  expect(repeatOf(reminder)).toBe('')
  expect(repeatOf({ ...reminder, repeat: 'daily' })).toBe('Every day')
  expect(repeatOf({ ...reminder, repeat: 'weekdays' })).toBe('Monday to Friday')
  expect(repeatOf({ ...reminder, repeat: 'weekly' })).toBe('Every Saturday')
})
