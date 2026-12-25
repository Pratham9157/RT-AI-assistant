/** Tests for the times of reminders in words. */
import { expect, test } from 'vitest'
import type { Reminder } from './events'
import { isMissed, repeatOf, whenOf } from './time'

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

test('a repeating reminder says on which days', () => {
  expect(repeatOf(reminder)).toBe('')
  expect(repeatOf({ ...reminder, repeat: 'daily' })).toBe('Every day')
  expect(repeatOf({ ...reminder, repeat: 'weekdays' })).toBe('Monday to Friday')
  expect(repeatOf({ ...reminder, repeat: 'weekly' })).toBe('Every Saturday')
})
