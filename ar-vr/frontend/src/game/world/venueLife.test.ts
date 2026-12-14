import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { VenueLifeLayer } from './venueLife'
import { siteForDestination } from './destinations'
import { getVenueBlueprint } from '../../lib/venues3d'

describe('venue life inhabitants (Priority 4)', () => {
  const site = siteForDestination('luxury-shopping-avenue')!
  const blueprint = getVenueBlueprint('luxury-shopping-avenue')!

  it('staffs the avenue with the persistent shopkeeper at her post during opening hours', () => {
    const scene = new THREE.Scene()
    const layer = new VenueLifeLayer(scene, site, blueprint, 12)
    expect(layer.plan.map(entry => entry.npcId)).toEqual(['juno', 'sora', 'theo'])
    expect(layer.plan.map(entry => entry.role)).toEqual(['shopkeeper', 'cashier', 'shopper'])
    expect(layer.plan[0].stationed).toBe(true)
    expect(layer.plan[1].stationed).toBe(true)
    expect(layer.plan[2].stationed).toBe(false)

    const before = layer.inhabitantPositions()
    // Player far away: staff hold their posts, the shopper strolls.
    layer.update(0.5, 1, { x: 9999, z: 9999 })
    const after = layer.inhabitantPositions()
    expect(after[0].x).toBeCloseTo(before[0].x)
    expect(after[0].z).toBeCloseTo(before[0].z)
    expect(after[1].x).toBeCloseTo(before[1].x)
    layer.dispose(scene)
  })

  it('stands staff down after closing so nobody holds an empty post', () => {
    const scene = new THREE.Scene()
    const layer = new VenueLifeLayer(scene, site, blueprint, 22)
    expect(layer.plan.every(entry => !entry.stationed)).toBe(true)
    layer.dispose(scene)
  })
})
