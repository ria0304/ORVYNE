import { describe, expect, it } from 'vitest'
import {
  describeDue, dueReminders, isReminderRequest, normalizeReminder, normalizeReminders,
  parseReminderCommand, type LunaReminder,
} from './lunaReminders'

const NOW = new Date('2026-12-10T15:00:00')

const reminder = (overrides: Partial<LunaReminder> = {}): LunaReminder => ({
  reminderId: 'rem_1',
  text: 'Water the plants',
  dueAt: '2026-12-10T15:05:00.000Z',
  completedAt: null,
  createdAt: null,
  overdue: false,
  ...overrides,
})

describe('parseReminderCommand', () => {
  it('parses a relative reminder', () => {
    const parsed = parseReminderCommand('remind me to water the plants in 10 minutes', NOW)!
    expect(parsed.text).toBe('water the plants')
    expect(parsed.dueAt.getTime()).toBe(NOW.getTime() + 10 * 60_000)
  })

  it('parses "in N hours to X"', () => {
    const parsed = parseReminderCommand('remind me in 2 hours to call mom', NOW)!
    expect(parsed.text).toBe('call mom')
    expect(parsed.dueAt.getTime()).toBe(NOW.getTime() + 120 * 60_000)
  })

  it('parses an absolute time later today', () => {
    const parsed = parseReminderCommand('remind me at 18:30 to cook dinner', NOW)!
    expect(parsed.text).toBe('cook dinner')
    expect(parsed.dueAt.getHours()).toBe(18)
    expect(parsed.dueAt.getMinutes()).toBe(30)
    expect(parsed.dueAt.getDate()).toBe(NOW.getDate())
  })

  it('rolls a past absolute time to tomorrow', () => {
    const parsed = parseReminderCommand('remind me to stretch at 09:00', NOW)!
    expect(parsed.text).toBe('stretch')
    expect(parsed.dueAt.getDate()).toBe(NOW.getDate() + 1)
  })

  it('understands am/pm', () => {
    const parsed = parseReminderCommand('remind me at 7pm to eat', NOW)!
    expect(parsed.dueAt.getHours()).toBe(19)
  })

  it('rejects requests without a usable time or task', () => {
    expect(parseReminderCommand('remind me to feed the cat', NOW)).toBeNull()
    expect(parseReminderCommand('remind me in 0 minutes to x', NOW)).toBeNull()
    expect(parseReminderCommand('remind me at 25:00 to x', NOW)).toBeNull()
    expect(parseReminderCommand('remind me in 10 minutes', NOW)).toBeNull()
    expect(parseReminderCommand('remind me at 6pm in 10 minutes to x', NOW)).toBeNull()
    expect(parseReminderCommand('what is the weather', NOW)).toBeNull()
    expect(isReminderRequest('remind me to dance')).toBe(true)
    expect(isReminderRequest('tell me a joke')).toBe(false)
  })
})

describe('normalizeReminder', () => {
  it('accepts a valid API row and rejects malformed ones', () => {
    const row = normalizeReminder({
      reminder_id: 'rem_1', text: 'Water', due_at: '2026-12-10T15:05:00+00:00', overdue: true,
    })!
    expect(row.reminderId).toBe('rem_1')
    expect(row.overdue).toBe(true)
    expect(normalizeReminder({ reminder_id: '', text: 'x', due_at: '2026-12-10T15:05:00Z' })).toBeNull()
    expect(normalizeReminder({ reminder_id: 'r', text: 'x', due_at: 'not-a-date' })).toBeNull()
    expect(normalizeReminders('nope')).toEqual([])
  })

  it('deduplicates rows', () => {
    const row = { reminder_id: 'rem_1', text: 'Water', due_at: '2026-12-10T15:05:00+00:00' }
    expect(normalizeReminders([row, row])).toHaveLength(1)
  })
})

describe('dueReminders', () => {
  const now = new Date('2026-12-10T15:00:00Z')
  it('returns only pending, due, unannounced reminders in due order', () => {
    const list = [
      reminder({ reminderId: 'later', dueAt: '2026-12-10T16:00:00Z' }),
      reminder({ reminderId: 'due2', dueAt: '2026-12-10T14:59:00Z' }),
      reminder({ reminderId: 'due1', dueAt: '2026-12-10T14:00:00Z' }),
      reminder({ reminderId: 'done', dueAt: '2026-12-10T13:00:00Z', completedAt: '2026-12-10T14:00:00Z' }),
      reminder({ reminderId: 'announced', dueAt: '2026-12-10T13:30:00Z' }),
    ]
    const due = dueReminders(list, now, new Set(['announced']))
    expect(due.map(r => r.reminderId)).toEqual(['due1', 'due2'])
  })
})

describe('describeDue', () => {
  it('describes upcoming, imminent and overdue times', () => {
    expect(describeDue('2026-12-10T15:10:00Z', new Date('2026-12-10T15:00:00Z'))).toBe('in 10 min')
    expect(describeDue('2026-12-10T15:00:00Z', new Date('2026-12-10T15:00:00Z'))).toBe('now')
    expect(describeDue('2026-12-10T14:00:00Z', new Date('2026-12-10T15:00:00Z'))).toBe('overdue by 60 min')
    expect(describeDue('2026-12-10T18:00:00Z', new Date('2026-12-10T15:00:00Z'))).toBe('in 3 h')
  })
})
