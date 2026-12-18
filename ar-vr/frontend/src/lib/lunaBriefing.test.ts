import { describe, expect, it } from 'vitest'
import { formatLunaBriefing } from './lunaBriefing'

describe('formatLunaBriefing', () => {
  it('renders the structured gateway briefing instead of falling back', () => {
    const text = formatLunaBriefing({
      greeting: 'Good morning',
      headline: '1 thing(s) could use your attention.',
      sections: [
        { key: 'reminders', title: 'Reminders', count: 1, lines: ['Overdue: Water the plants'] },
        { key: 'events', title: "What's on", count: 1, lines: ['Spring trend: Jewel tones, sharp shoulders.', 'Blossom Brunch at The Lane café — invited; dress: Pastel spring layers'] },
      ],
    })
    expect(text).toContain('Good morning — 1 thing(s) could use your attention.')
    expect(text).toContain('Reminders: Overdue: Water the plants')
    expect(text).toContain("What's on: Spring trend: Jewel tones, sharp shoulders. · Blossom Brunch")
  })

  it('prefers a plain-text body when a provider returns one', () => {
    expect(formatLunaBriefing({ body: '  Short briefing.  ' })).toBe('Short briefing.')
    expect(formatLunaBriefing({ text: 'Text briefing.' })).toBe('Text briefing.')
  })

  it('returns an empty string for unusable payloads', () => {
    expect(formatLunaBriefing(null)).toBe('')
    expect(formatLunaBriefing({})).toBe('')
    expect(formatLunaBriefing({ sections: [{ title: 'Empty', lines: [] }] })).toBe('Empty')
  })
})
