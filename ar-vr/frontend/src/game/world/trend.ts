/**
 * Weekly Trend Engine data (Pack 7, F7.4) — frontend mirror of the backend
 * table in `game_events.TRENDS` / `season_for_day`. Keep the two in sync:
 * backend tests and this file's tests both pin week 0 and the season cycle.
 * Trends change weekly (7 world days); NPCs talk about them, boutique
 * window displays tint to the trend accent, and trend-matching looks are
 * shown with their match % in the Events drawer.
 */

import { classifyHex } from '../../lib/styleFeatures'
import type { Season } from '../../lib/environment'

export const SEASON_DAYS = 28
export const SEASONS: Season[] = ['spring', 'summer', 'autumn', 'winter']

export function seasonForDay(dayIndex: number): Season {
  const day = Number.isFinite(dayIndex) ? Math.max(0, Math.floor(dayIndex)) : 0
  return SEASONS[Math.floor(day / SEASON_DAYS) % SEASONS.length]
}

export interface Trend {
  family: string
  tags: string[]
  silhouette: string
  mood: string
  accent: string
  label: string
  week_index: number
}

export const TRENDS: Omit<Trend, 'week_index'>[] = [
  { family: 'jewel', tags: ['bright', 'cool'], silhouette: 'sharp tailoring', mood: 'confident', accent: '#7a1f2b', label: 'Jewel tones, sharp shoulders' },
  { family: 'warm', tags: ['warm'], silhouette: 'soft knits', mood: 'cosy', accent: '#c68b59', label: 'Warm camel layers' },
  { family: 'pale', tags: ['pale', 'neutral'], silhouette: 'floaty dresses', mood: 'dreamy', accent: '#e9dcc6', label: 'Pale, floaty layers' },
  { family: 'bright', tags: ['bright'], silhouette: 'bold colour-blocking', mood: 'playful', accent: '#e0a86a', label: 'Bold colour-blocking' },
  { family: 'dark', tags: ['dark', 'neutral'], silhouette: 'sleek monochrome', mood: 'after-dark', accent: '#23202a', label: 'Sleek monochrome' },
  { family: 'cool', tags: ['cool'], silhouette: 'clean lines', mood: 'calm', accent: '#33524f', label: 'Cool greens and blues' },
]

export function trendForWeek(weekIndex: number): Trend {
  const week = Number.isFinite(weekIndex) ? Math.max(0, Math.floor(weekIndex)) : 0
  return { ...TRENDS[week % TRENDS.length], week_index: week }
}

export function trendForDay(dayIndex: number): Trend {
  const day = Number.isFinite(dayIndex) ? Math.max(0, Math.floor(dayIndex)) : 0
  return trendForWeek(Math.floor(day / 7))
}

/** 0..100 share of look colours matching the trend families. */
export function trendMatchPercent(colours: (string | undefined | null)[], trend: Trend): number {
  const rows = colours.filter(Boolean) as string[]
  if (!rows.length) return 0
  const tags = new Set(trend.tags)
  const matched = rows.filter(c => classifyHex(c).some(family => tags.has(family))).length
  return Math.round((matched / rows.length) * 100)
}
