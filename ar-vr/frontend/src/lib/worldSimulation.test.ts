import { describe, expect, it } from 'vitest'
import { advanceWorldHour, formatWorldHour, roomActivity, weatherIcon, worldPeriod } from './worldSimulation'

describe('world simulation', () => {
  it('advances and wraps the world hour deterministically', () => {
    expect(advanceWorldHour(0.9, 30)).toBeCloseTo(0.05, 5)
    expect(advanceWorldHour(Number.NaN, 10)).toBe(0.35)
    expect(formatWorldHour(0.5)).toBe('12:00')
    expect(formatWorldHour(0.35)).toBe('08:24')
  })

  it('derives day periods', () => {
    expect(worldPeriod(0.1)).toBe('night')
    expect(worldPeriod(0.3)).toBe('morning')
    expect(worldPeriod(0.6)).toBe('day')
    expect(worldPeriod(0.9)).toBe('evening')
  })

  it('produces room-specific activities', () => {
    expect(roomActivity('kitchen', 0.3)).toBe('Breakfast is ready')
    expect(roomActivity('bedroom', 0.1)).toBe('Sleeping')
    expect(roomActivity('jewellery studio', 0.6)).toBe('Designing jewellery')
    expect(roomActivity(null, 0.1)).toBe('Room is quiet')
  })

  it('exposes weather icons', () => {
    expect(weatherIcon('clear')).toBe('☀️')
    expect(weatherIcon('cloudy')).toBe('☁️')
    expect(weatherIcon('rain')).toBe('🌧️')
  })
})
