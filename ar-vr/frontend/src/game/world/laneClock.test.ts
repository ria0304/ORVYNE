import { describe, expect, it } from 'vitest'
import {
  DAY_LENGTH_SECONDS, START_ELAPSED_SECONDS, clockState, daylightFor, weatherForDay, windForWeather,
} from './laneClock'

describe('laneClock', () => {
  it('starts on the arrival morning at 08:24', () => {
    const state = clockState(0)
    expect(state.timeOfDay).toBeCloseTo(START_ELAPSED_SECONDS / DAY_LENGTH_SECONDS, 5)
    expect(state.hour).toBeCloseTo(8.4, 5)
    expect(state.label).toBe('08:24')
    expect(state.dayIndex).toBe(0)
    expect(state.isNight).toBe(false)
  })

  it('maps timeOfDay to hour exactly like lib/environment (0.25=06:00, 0.5=noon, 0.75=18:00)', () => {
    // START 84s + input 36s = 120s into the day = 0.5 (noon).
    expect(clockState(36).timeOfDay).toBeCloseTo(0.5, 5)
    expect(clockState(36).hour).toBeCloseTo(12, 5)
    expect(clockState(36).label).toBe('12:00')
    // input 96s -> 180s into the day = 0.75 (sunset, 18:00).
    expect(clockState(96).hour).toBeCloseTo(18, 5)
    expect(clockState(96).label).toBe('18:00')
    // input 156s -> wraps to day 1, 0.0 (midnight).
    const midnight = clockState(156)
    expect(midnight.dayIndex).toBe(1)
    expect(midnight.hour).toBeCloseTo(0, 5)
    expect(midnight.label).toBe('00:00')
  })

  it('wraps to the next day and stays deterministic', () => {
    const a = clockState(DAY_LENGTH_SECONDS * 3 + 36)
    const b = clockState(DAY_LENGTH_SECONDS * 3 + 36)
    expect(a).toEqual(b)
    expect(a.dayIndex).toBe(3)
    expect(a.hour).toBeCloseTo(12, 5)
  })

  it('treats pre-sunrise and post-sunset as night, never midday', () => {
    expect(clockState(0).isNight).toBe(false) // 08:24 arrival
    expect(clockState(36).isNight).toBe(false) // noon
    expect(clockState(156).isNight).toBe(true) // midnight
    expect(clockState(120).isNight).toBe(true) // ~21:36
  })

  it('label advances by world minutes as elapsed grows', () => {
    // 10 real seconds = 1 world hour (240s day).
    expect(clockState(10).label).toBe('09:24')
    expect(clockState(20).label).toBe('10:24')
  })

  it('weather is a pure function of the day index with sane proportions', () => {
    const counts = { clear: 0, cloudy: 0, rain: 0 }
    for (let day = 0; day < 240; day++) counts[weatherForDay(day)]++
    expect(counts.clear).toBeGreaterThan(100)
    expect(counts.cloudy).toBeGreaterThan(30)
    expect(counts.rain).toBeGreaterThan(10)
    expect(weatherForDay(7)).toBe(weatherForDay(7))
  })

  it('gives rain more wind than a clear day', () => {
    expect(windForWeather('rain')).toBeGreaterThan(windForWeather('cloudy'))
    expect(windForWeather('cloudy')).toBeGreaterThan(windForWeather('clear'))
  })

  it('survives negative and non-finite elapsed input', () => {
    expect(clockState(-50)).toEqual(clockState(0))
    expect(clockState(Number.NaN).hour).toBeCloseTo(clockState(0).hour, 5)
  })

  it('daylight peaks at noon and bottoms at midnight', () => {
    expect(daylightFor(0.5)).toBe(1)
    expect(daylightFor(0)).toBe(0)
    expect(daylightFor(0.25)).toBe(0)
  })
})
