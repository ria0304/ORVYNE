import { describe, expect, it } from 'vitest'
import { seasonForDay, trendForDay, trendForWeek, trendMatchPercent } from './trend'

describe('season + trend cycles (Pack 7)', () => {
  it('cycles seasons every 28 days', () => {
    expect(seasonForDay(0)).toBe('spring')
    expect(seasonForDay(27)).toBe('spring')
    expect(seasonForDay(28)).toBe('summer')
    expect(seasonForDay(84)).toBe('winter')
    expect(seasonForDay(112)).toBe('spring')
  })

  it('trend is deterministic per week and wraps', () => {
    expect(trendForDay(0).week_index).toBe(0)
    expect(trendForDay(13).week_index).toBe(1)
    expect(trendForWeek(6).family).toBe(trendForWeek(0).family)
    expect(trendForWeek(6).week_index).toBe(6)
  })

  it('matches the backend week-0 trend', () => {
    const trend = trendForDay(0)
    expect(trend.family).toBe('jewel')
    expect(trend.accent).toBe('#7a1f2b')
    expect(trend.tags).toEqual(['bright', 'cool'])
  })

  it('scores jewel looks above pale looks in jewel week', () => {
    const trend = trendForDay(0)
    const jewel = trendMatchPercent(['#1F6B4A', '#C9A24A'], trend)
    const pale = trendMatchPercent(['#F1E6D4', '#EFE6D8'], trend)
    expect(jewel).toBeGreaterThan(pale)
    expect(trendMatchPercent([], trend)).toBe(0)
  })
})
