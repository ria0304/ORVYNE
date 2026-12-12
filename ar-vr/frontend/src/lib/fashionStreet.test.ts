import { describe, expect, it } from 'vitest'
import { planCity } from './city'
import { createFashionStreet, planFrontages } from './fashionStreet'

describe('fashion street', () => {
  const plan = planCity(150)
  it('finds street-facing lots whose face points toward the nearest road edge', () => {
    const fronts = planFrontages(plan)
    expect(fronts.length).toBeGreaterThan(5)
    for (const f of fronts) {
      expect(f.width).toBeGreaterThanOrEqual(6)
      const block = plan.blocks.find(b => f.lot.cx >= b.x0 && f.lot.cx <= b.x1 && f.lot.cz >= b.z0 && f.lot.cz <= b.z1)!
      const toward = { west: [-1, 0], east: [1, 0], north: [0, -1], south: [0, 1] }[f.face]
      // The outward normal (sin yaw, cos yaw) matches the face direction.
      expect(Math.round(Math.sin(f.yaw))).toBe(toward[0])
      expect(Math.round(Math.cos(f.yaw))).toBe(toward[1])
      expect(block).toBeDefined()
    }
  })
  it('builds without a DOM and glows only after dusk', () => {
    let n = 0
    const street = createFashionStreet(plan, () => (n = (n * 7 + 3) % 10) / 10)
    expect(street.group.children.length).toBeGreaterThan(5)
    const glow = () => {
      let total = 0
      street.group.traverse(o => { const m = (o as { material?: { emissiveIntensity?: number } }).material; if (m && typeof m.emissiveIntensity === 'number') total += m.emissiveIntensity })
      return total
    }
    street.update(1, 0)
    const day = glow()
    street.update(0, 0)
    expect(glow()).toBeGreaterThan(day)
    street.dispose()
  })
})

describe('walk-in street shops', () => {
  const plan = planCity(150)
  let n = 0
  const street = createFashionStreet(plan, () => (n = (n * 7 + 3) % 10) / 10)

  it('creates shop venues that open the wardrobe or fitting room, with five wall segments each', () => {
    expect(street.venues.length).toBeGreaterThan(0)
    expect(street.colliders.length).toBe(street.venues.length * 5)
    for (const v of street.venues) {
      expect(v.id).toMatch(/^street-shop-\d+$/)
      expect(['wardrobe', 'fitting-room']).toContain(v.station)
      // Street rooms are wider than pavilions; a shopper near the side wall is
      // still inside, and the doorway remains outside the walkable interior.
      expect(v.interiorBounds?.halfWidth).toBeGreaterThan(2.4)
      expect(v.interiorBounds?.halfDepth).toBeGreaterThan(0)
      expect(v.rotation).toBeTypeOf('number')
    }
  })

  it('leaves the door open and walls solid', () => {
    const first = street.colliders.slice(0, 5)
    // Distance from a point to the nearest wall segment of this shop.
    const dist = (x: number, z: number) => Math.min(...first.map(c => {
      const dx = c.bx - c.ax, dz = c.bz - c.az
      const t = Math.max(0, Math.min(1, ((x - c.ax) * dx + (z - c.az) * dz) / (dx * dx + dz * dz || 1)))
      return Math.hypot(x - (c.ax + t * dx), z - (c.az + t * dz)) - c.r
    }))
    const v = street.venues[0]
    expect(dist(v.position.x, v.position.z)).toBeGreaterThan(0.5) // standing inside is free
    const wallMid = { x: (first[0].ax + first[0].bx) / 2, z: (first[0].az + first[0].bz) / 2 }
    expect(dist(wallMid.x, wallMid.z)).toBeLessThan(0)
    // The door is the gap between the two front segments.
    const gapMid = { x: (first[2].bx + first[3].ax) / 2, z: (first[2].bz + first[3].az) / 2 }
    expect(dist(gapMid.x, gapMid.z)).toBeGreaterThan(0.9)
  })
})
