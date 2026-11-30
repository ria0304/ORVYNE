import { describe, expect, it } from 'vitest'
import { auraStarsCount, DISTRICT_VENUES, nearestVenue } from './district'

describe('district & GTA HUD helpers', () => {
  it('finds the nearest district venue within range', () => {
    const hit = nearestVenue({ x: 0.5, z: -22.5 }, DISTRICT_VENUES, 5)
    expect(hit?.venue.id).toBe('velaris-atelier')
    expect(nearestVenue({ x: 0, z: 0 }, DISTRICT_VENUES, 5)).toBeNull()
  })

  it('computes 1 to 5 Aura stars from harmony, outfit, and level', () => {
    expect(auraStarsCount({ homeHarmonyAvg: 0, equippedCount: 0, globalLevel: 1 })).toBe(1)
    expect(auraStarsCount({ homeHarmonyAvg: 65, equippedCount: 2, globalLevel: 3 })).toBe(5)
  })
})
