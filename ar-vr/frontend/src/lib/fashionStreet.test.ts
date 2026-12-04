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
    street.update(1, 0)
    const sign = street.group.children[0].children.find(c => (c as { material?: { emissiveIntensity?: number } }).material?.emissiveIntensity !== undefined) as unknown as { material: { emissiveIntensity: number } }
    const day = sign.material.emissiveIntensity
    street.update(0, 0)
    expect(sign.material.emissiveIntensity).toBeGreaterThan(day)
    street.dispose()
  })
})
