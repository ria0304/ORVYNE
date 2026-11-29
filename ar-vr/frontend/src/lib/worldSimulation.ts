import type { Weather } from './environment'
import { functionIcon, functionLabel } from './roomFunctions'

export const WORLD_DAY_SECONDS = 120

export function advanceWorldHour(hour: number, elapsedSeconds: number, cycleSeconds = WORLD_DAY_SECONDS): number {
  if (!Number.isFinite(hour) || !Number.isFinite(elapsedSeconds) || cycleSeconds <= 0) return 0.35
  return (((hour + elapsedSeconds / cycleSeconds) % 1) + 1) % 1
}

export function formatWorldHour(hour: number): string {
  const safe = Number.isFinite(hour) ? (((hour % 1) + 1) % 1) : 0
  const totalMinutes = Math.floor(safe * 24 * 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`
}

export function worldPeriod(hour: number): 'morning' | 'day' | 'evening' | 'night' {
  const safe = Number.isFinite(hour) ? (((hour % 1) + 1) % 1) : 0
  if (safe < 0.25) return 'night'
  if (safe < 0.5) return 'morning'
  if (safe < 0.75) return 'day'
  return 'evening'
}

export function roomActivity(functionId: string | null | undefined, hour: number): string {
  const period = worldPeriod(hour)
  const fn = functionId ?? 'unassigned'
  const table: Record<string, Partial<Record<typeof period, string>>> = {
    bedroom: { morning: 'Waking up', day: 'Resting', evening: 'Winding down', night: 'Sleeping' },
    kitchen: { morning: 'Breakfast is ready', day: 'Cooking', evening: 'Dinner is ready', night: 'Kitchen is quiet' },
    living: { morning: 'Morning light', day: 'Relaxing', evening: 'Movie time', night: 'Lights low' },
    wardrobe: { morning: 'Choosing an outfit', day: 'Wardrobe open', evening: 'Planning tomorrow', night: 'Wardrobe closed' },
    'fitting-room': { morning: 'TryOn studio open', day: 'Trying garments', evening: 'Final fittings', night: 'Studio closed' },
    'jewellery studio': { morning: 'Sketching designs', day: 'Designing jewellery', evening: 'Polishing pieces', night: 'Studio closed' },
    studio: { morning: 'Studio warming up', day: 'Creating', evening: 'Reviewing work', night: 'Studio closed' },
    office: { morning: 'Planning the day', day: 'Working', evening: 'Wrapping up', night: 'Office closed' },
    bathroom: { morning: 'Morning routine', day: 'Available', evening: 'Evening routine', night: 'Quiet' },
    dining: { morning: 'Breakfast table', day: 'Table ready', evening: 'Dinner table', night: 'Table cleared' },
    hallway: { morning: 'Doors opening', day: 'Foot traffic', evening: 'Lights on', night: 'Quiet corridors' },
    storage: { morning: 'Supplies sorted', day: 'Storage available', evening: 'Inventory check', night: 'Storage locked' },
  }
  return table[fn]?.[period]
    ?? (period === 'night' ? 'Room is quiet' : 'Room is available')
}

export function simulationForRoom(functionId: string | null | undefined, hour: number) {
  return {
    icon: functionIcon(functionId),
    label: functionLabel(functionId),
    activity: roomActivity(functionId, hour),
  }
}

export const weatherIcon = (weather: Weather): string => (
  weather === 'rain' ? '🌧️' : weather === 'cloudy' ? '☁️' : '☀️'
)
