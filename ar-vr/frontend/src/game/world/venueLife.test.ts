import { beforeEach, describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { resetVenueAgentState, VenueLifeLayer, venueDoorway } from './venueLife'
import { siteForDestination } from './destinations'
import { getVenueBlueprint } from '../../lib/venues3d'

describe('venue life inhabitants (Priority 4)', () => {
  beforeEach(() => resetVenueAgentState())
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

  it('uses the venue doorway as a real threshold for wanderers', () => {
    const door = venueDoorway(blueprint)
    expect(Math.abs(door.x)).toBeLessThanOrEqual(blueprint.size.width / 2)
    expect(Math.abs(door.z)).toBeLessThanOrEqual(blueprint.size.depth / 2)
  })

  it('walks wanderers physically out of the door onto the pavement (no vanishing)', () => {
    const scene = new THREE.Scene()
    const layer = new VenueLifeLayer(scene, site, blueprint, 12)
    let sawOutside = false
    let sawHidden = false
    for (let step = 0; step < 1200 && !sawOutside; step++) {
      layer.update(0.1, step * 0.1, { x: 9999, z: 9999 })
      const positions = layer.inhabitantPositions()
      if (positions.some(entry => entry.outside)) sawOutside = true
      if (layer.group.children.some(child => !child.visible)) sawHidden = true
    }
    expect(sawOutside).toBe(true)
    expect(sawHidden).toBe(false)
    layer.dispose(scene)
  })

  it('exposes the nearest talkable inhabitant with role, activity and memory', () => {
    const scene = new THREE.Scene()
    const layer = new VenueLifeLayer(scene, site, blueprint, 12)
    layer.remember('juno', 'saw the player straighten the window display')
    const post = layer.group.children[0].position
    const near = layer.nearest(post.x, post.z, 3)
    expect(near?.npcId).toBe('juno')
    expect(near?.role).toBe('shopkeeper')
    expect(near?.activity).toBeTruthy()
    expect(near?.line).toContain('window display')
    expect(layer.nearest(9999, 9999, 3)).toBeNull()
    layer.dispose(scene)
  })

  it('carries position and memories across stream-out/stream-in', () => {
    const scene = new THREE.Scene()
    const first = new VenueLifeLayer(scene, site, blueprint, 12)
    first.update(0.5, 1, { x: 9999, z: 9999 })
    const moved = first.inhabitantPositions()[2]
    first.remember('theo', 'saw the new window display')
    first.dispose(scene)

    const second = new VenueLifeLayer(scene, site, blueprint, 12)
    const resumed = second.inhabitantPositions()[2]
    expect(resumed.x).toBeCloseTo(moved.x, 3)
    expect(resumed.z).toBeCloseTo(moved.z, 3)
    expect(second.memoryFor('theo')).toContain('saw the new window display')
    second.dispose(scene)
  })
})
