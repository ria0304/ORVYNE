import { describe, expect, it } from 'vitest'
import { CITY_BOUNDS } from '../world/destinations'
import { MAP_DESTINATIONS, MAP_ROADS, minimapPoint } from './minimap'

describe('minimap city fit (R2 B4)', () => {
  it('maps the city corners inside the canvas', () => {
    const w = 168, h = 132
    for (const [x, z] of [
      [CITY_BOUNDS.minX, CITY_BOUNDS.minZ],
      [CITY_BOUNDS.maxX, CITY_BOUNDS.maxZ],
      [CITY_BOUNDS.minX, CITY_BOUNDS.maxZ],
      [CITY_BOUNDS.maxX, CITY_BOUNDS.minZ],
    ] as const) {
      const p = minimapPoint(x, z, w, h)
      expect(p.x).toBeGreaterThanOrEqual(0)
      expect(p.x).toBeLessThanOrEqual(w)
      expect(p.y).toBeGreaterThanOrEqual(0)
      expect(p.y).toBeLessThanOrEqual(h)
    }
  })

  it('keeps north up: smaller z maps higher (smaller canvas y)', () => {
    expect(minimapPoint(0, -40, 168, 132).y).toBeLessThan(minimapPoint(0, 10, 168, 132).y)
    expect(minimapPoint(-20, 0, 168, 132).x).toBeLessThan(minimapPoint(20, 0, 168, 132).x)
  })

  it('carries a dot for every destination site and the avenue roads', () => {
    expect(MAP_DESTINATIONS).toHaveLength(24)
    const ids = new Set(MAP_DESTINATIONS.map(d => d.id))
    expect(ids.size).toBe(24)
    expect(MAP_ROADS.length).toBeGreaterThanOrEqual(5)
    for (const d of MAP_DESTINATIONS) {
      const p = minimapPoint(d.x, d.z, 168, 132)
      expect(p.x).toBeGreaterThanOrEqual(0)
      expect(p.x).toBeLessThanOrEqual(168)
      expect(p.y).toBeGreaterThanOrEqual(0)
      expect(p.y).toBeLessThanOrEqual(132)
    }
  })
})
