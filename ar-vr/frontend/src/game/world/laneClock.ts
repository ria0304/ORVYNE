import type { Season, Weather } from '../../lib/environment'

/**
 * Pure Lane clock for Pack 1 ("a living Lane").
 *
 * One world day lasts DAY_LENGTH_SECONDS of real time. The mapping to the
 * 0..1 timeOfDay expected by lib/environment.createEnvironment is:
 *   0.00 midnight · 0.25 sunrise (06:00) · 0.50 noon (12:00) · 0.75 sunset (18:00)
 * so hour = timeOfDay * 24, exactly as lib/environment.hourOf defines.
 *
 * Weather is deterministic per world-day (seeded by day index) so a given
 * day always plays the same and unit tests are stable. No randomness, no
 * Date/Math.random: the same elapsed seconds always give the same sky.
 */

export const DAY_LENGTH_SECONDS = 240
/** Start at 08:24 world time so the first minutes are a bright morning. */
export const START_ELAPSED_SECONDS = 84
export const SEASON: Season = 'spring'
export const SEASON_DAYS = 28
const SEASON_CYCLE: Season[] = ['spring', 'summer', 'autumn', 'winter']

/** Season for a world day (28-day seasons, Pack 7 F7.7). */
export function seasonForDay(dayIndex: number): Season {
  const day = Number.isFinite(dayIndex) ? Math.max(0, Math.floor(dayIndex)) : 0
  return SEASON_CYCLE[Math.floor(day / SEASON_DAYS) % SEASON_CYCLE.length]
}

export interface LaneClockState {
  /** Season of this world day (Pack 7). */
  season: Season
  /** 0..1, for createEnvironment().update */
  timeOfDay: number
  /** 0..23.999 fractional world hour */
  hour: number
  /** Whole world days elapsed since the clock started (day 0 = arrival day) */
  dayIndex: number
  weather: Weather
  wind: number
  isNight: boolean
  /** 'HH:MM' world time for the HUD */
  label: string
}

const clampElapsed = (elapsed: number): number =>
  Number.isFinite(elapsed) && elapsed > 0 ? elapsed : 0

/** Deterministic 0..1 hash for a day index (stable across runs/machines). */
export function dayHash(dayIndex: number): number {
  let x = (Math.floor(dayIndex) + 1) * 2654435761
  x = (x ^ (x >>> 15)) >>> 0
  x = (x * 2246822519) >>> 0
  x = (x ^ (x >>> 13)) >>> 0
  return x / 4294967296
}

/** Weather for a world day: ~60% clear, ~25% cloudy, ~15% rain. */
export function weatherForDay(dayIndex: number): Weather {
  const roll = dayHash(dayIndex)
  if (roll < 0.6) return 'clear'
  if (roll < 0.85) return 'cloudy'
  return 'rain'
}

export function windForWeather(weather: Weather): number {
  if (weather === 'rain') return 0.6
  if (weather === 'cloudy') return 0.3
  return 0.1
}

export function clockState(elapsedSeconds: number): LaneClockState {
  const elapsed = clampElapsed(elapsedSeconds) + START_ELAPSED_SECONDS
  const dayIndex = Math.floor(elapsed / DAY_LENGTH_SECONDS)
  const withinDay = elapsed - dayIndex * DAY_LENGTH_SECONDS
  const timeOfDay = withinDay / DAY_LENGTH_SECONDS
  const hour = timeOfDay * 24
  const weather = weatherForDay(dayIndex)
  const totalMinutes = Math.floor(timeOfDay * 24 * 60 + 1e-6)
  const wholeHour = Math.floor(totalMinutes / 60) % 24
  const minute = totalMinutes % 60
  const label = `${String(wholeHour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`
  return {
    season: seasonForDay(dayIndex),
    timeOfDay,
    hour,
    dayIndex,
    weather,
    wind: windForWeather(weather),
    // Night = before sunrise or after sunset (mirrors environment elevation).
    isNight: hour < 6 || hour >= 18,
    label,
  }
}

/** Daylight factor 0 (deep night) .. 1 (full day), same curve as the city lib. */
export function daylightFor(timeOfDay: number): number {
  const t = ((timeOfDay % 1) + 1) % 1
  return Math.min(1, Math.max(0, Math.sin((t - 0.25) * Math.PI * 2) * 1.5))
}
