import { describe, expect, it } from 'vitest'
import {
  classifyHex, colourDistance, danceJudgement, isInPalette, paletteMatchPercent, scoreDanceHits,
} from './styleFeatures'

describe('dance judgement windows (forgiving, mirrors gateway)', () => {
  it('grades offsets at the shared thresholds', () => {
    expect(danceJudgement(0)).toBe('perfect')
    expect(danceJudgement(90)).toBe('perfect')
    expect(danceJudgement(-120)).toBe('good')
    expect(danceJudgement(300)).toBe('ok')
    expect(danceJudgement(301)).toBe('miss')
  })

  it('scores a full chart with combo tracking', () => {
    const notes = Array.from({ length: 10 }, (_, index) => ({ index, lane: index % 4 }))
    const hits = notes.map(n => ({ note_index: n.index, offset_ms: n.index === 9 ? 250 : 10 }))
    const result = scoreDanceHits(notes, hits)
    expect(result.counts.perfect).toBe(9)
    expect(result.counts.ok).toBe(1)
    expect(result.maxCombo).toBe(10)
    expect(result.grade).toBe('S')
  })

  it('keeps the best offset when a note is tapped twice', () => {
    const notes = [{ index: 0, lane: 0 }]
    const result = scoreDanceHits(notes, [
      { note_index: 0, offset_ms: 290 },
      { note_index: 0, offset_ms: 20 },
    ])
    expect(result.counts.perfect).toBe(1)
    expect(result.percent).toBe(100)
  })

  it('empty chart scores zero percent, grade D', () => {
    const result = scoreDanceHits([], [])
    expect(result.percent).toBe(0)
    expect(result.grade).toBe('D')
  })
})

describe('colour helpers (mirror gateway classify_colour)', () => {
  it('classifies warm and cool hexes', () => {
    expect(classifyHex('#C68B59')).toContain('warm')
    expect(classifyHex('#1B2A4A')).toContain('cool')
    expect(classifyHex('#F1E6D4')).toContain('pale')
  })

  it('measures palette match against season tags', () => {
    const springTags = ['warm', 'bright', 'pale']
    expect(paletteMatchPercent(['#C68B59', '#D9B99B', '#A9522F'], springTags)).toBeGreaterThan(0)
    expect(isInPalette('#C68B59', springTags)).toBe(true)
    expect(isInPalette('#1B2A4A', springTags)).toBe(false)
    expect(paletteMatchPercent([], springTags)).toBe(0)
  })

  it('computes RGB distance', () => {
    expect(colourDistance('#000000', '#000000')).toBe(0)
    expect(colourDistance('#FF7F6B', '#1B2A4A')).toBeGreaterThan(150)
    expect(colourDistance('not-a-colour', '#FFFFFF')).toBe(442)
  })
})
