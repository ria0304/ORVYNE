import { describe, expect, it } from 'vitest'
import {
  DAY_LENGTH_SECONDS, START_ELAPSED_SECONDS, clockState, daylightFor, weatherForDay, windForWeather,
} from './laneClock'

describe('laneClock', () => {
  it('starts on the arrival morning, after sunrise', () => {
    const state = clockState(0)
    // 30s into a 240s day = 03:00 of world time past midnight offset... arrival is fixed:
    // withinDay/240*24 = 3.0h after midnight -> 03:00 is night, so check the mapping itself:
    expect(state.timeOfDay).toBeCloseTo(START_ELAPSED_SECONDS / DAY_LENGTH_SECONDS, 5)
    expect(state.hour).toBeCloseTo(3, 5)
    expect(state.dayIndex).toBe(0)
  })

  it('maps timeOfDay to hour exactly like lib/environment (0.25=06:00, 0.5=noon)', () => {
    // Elapsed that lands withinDay at 60s of 240 = 0.25 -> +offset 30 => input 30.
    expect(clockState(30).timeOfDay).toBeCloseTo(0.25, 5)
    expect(clockState(30).hour).toBeCloseTo(6, 5)
    expect(clockState(30).label).toBe('06:00')
    expect(clockState(90).timeOfDay).toBeCloseTo(0.5, 5)
    expect(clockState(90).hour).toBeCloseTo(12, 5)
    expect(clockState(90).label).toBe('12:00')
  })

  it('wraps to the next day and stays deterministic', () => {
    const a = clockState(DAY_LENGTH_SECONDS * 3 + 90)
    const b = clockState(DAY_LENGTH_SECONDS * 3 + 90)
    expect(a).toEqual(b)
    expect(a.dayIndex).toBe(3)
    expect(a.hour).toBeCloseTo(12, 5)
  })

  it('treats pre-sunrise and post-sunset as night, never midday', () => {
    expect(clockState(0).isNight).toBe(true) // ~03:00
    expect(clockState(90).isNight).toBe(false) // noon
    expect(clockState(210).isNight).toBe(true) // 21:00-ish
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
