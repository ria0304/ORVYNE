import { describe, expect, it } from 'vitest'
import { briefingSpeech, formatLunaBriefing, normalizeBriefing } from './lunaBriefing'

const raw = {
  greeting: 'Good morning',
  headline: '2 thing(s) could use your attention.',
  sections: [
    { key: 'reminders', title: 'Reminders', count: 1, lines: ['Water the plants at 09:30'] },
    { key: 'pets', title: 'Companions', count: 0, lines: ['All companions are content.'] },
    { key: 'communities', title: 'Communities', count: 1, lines: ['Invitation to Evening Readers'] },
    { key: 'memories', title: 'Recently', count: 2, lines: ['Adopted a companion', 'Set a reminder'] },
  ],
  generated_at: '2026-12-10T09:00:00+00:00',
}

describe('normalizeBriefing', () => {
  it('accepts a valid briefing and clamps sections', () => {
    const briefing = normalizeBriefing(raw)!
    expect(briefing.greeting).toBe('Good morning')
    expect(briefing.sections).toHaveLength(4)
    expect(briefing.sections[0].lines).toEqual(['Water the plants at 09:30'])
  })

  it('rejects payloads without a section list and drops malformed sections', () => {
    expect(normalizeBriefing(null)).toBeNull()
    expect(normalizeBriefing({ greeting: 'Hi' })).toBeNull()
    const briefing = normalizeBriefing({ sections: [{ key: 'reminders', count: -3, lines: ['x', 42] }, {}] })!
    expect(briefing.sections).toHaveLength(1)
    expect(briefing.sections[0].count).toBe(0)
    expect(briefing.sections[0].lines).toEqual(['x'])
  })
})

describe('briefingSpeech', () => {
  it('speaks the headline and only the sections that need attention', () => {
    const speech = briefingSpeech(normalizeBriefing(raw)!)
    expect(speech).toContain('Good morning')
    expect(speech).toContain('2 thing(s) could use your attention.')
    expect(speech).toContain('Reminders: Water the plants at 09:30.')
    expect(speech).toContain('Communities: Invitation to Evening Readers.')
    expect(speech).not.toContain('Companions')
  })

  it('keeps speech short enough to say out loud', () => {
    const speech = briefingSpeech(normalizeBriefing(raw)!, 80)
    expect(speech.length).toBeLessThanOrEqual(80)
    expect(speech.endsWith('…')).toBe(true)
  })
})

describe('formatLunaBriefing', () => {
  it('renders the structured gateway briefing instead of falling back', () => {
    const text = formatLunaBriefing({
      greeting: 'Good morning',
      headline: '1 thing(s) could use your attention.',
      sections: [
        { key: 'reminders', title: 'Reminders', count: 1, lines: ['Overdue: Water the plants'] },
        { key: 'events', title: "What's on", count: 1, lines: ['Spring trend: Jewel tones, sharp shoulders.', 'Blossom Brunch at The Lane café — invited'] },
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
  })
})
