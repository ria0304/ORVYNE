import { beforeEach, describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { hydrateVenueAgents, resetVenueAgentState, snapshotVenueAgents, VenueLifeLayer, venueDoorway } from './venueLife'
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

  it('detours around a wall collider instead of walking through it', () => {
    const scene = new THREE.Scene()
    const { width, depth } = blueprint.size
    const rx = Math.max(2, width / 4 - 1)
    const rz = Math.max(2, depth / 4 - 1)
    // Partial wall across the walking loop's west-east legs.
    const wall = { ax: 0, az: -rz, bx: 0, bz: 0, r: 0.16 }
    const layer = new VenueLifeLayer(scene, site, blueprint, 12, [wall])
    const segDist = (px: number, pz: number) => {
      const dx = wall.bx - wall.ax, dz = wall.bz - wall.az
      const t = Math.max(0, Math.min(1, ((px - wall.ax) * dx + (pz - wall.az) * dz) / (dx * dx + dz * dz)))
      return Math.hypot(px - (wall.ax + dx * t), pz - (wall.az + dz * t))
    }
    const start = layer.inhabitantPositions()[2]
    let minDist = Infinity
    let maxTravel = 0
    for (let step = 0; step < 900; step++) {
      layer.update(0.1, step * 0.1, { x: 9999, z: 9999 })
      const theo = layer.inhabitantPositions()[2]
      minDist = Math.min(minDist, segDist(theo.x, theo.z))
      maxTravel = Math.max(maxTravel, Math.hypot(theo.x - start.x, theo.z - start.z))
    }
    expect(maxTravel).toBeGreaterThan(3)
    expect(minDist).toBeGreaterThan(0.4)
    layer.dispose(scene)
  })

  it('snapshots agents for server persistence and rehydrates them', () => {
    const scene = new THREE.Scene()
    const first = new VenueLifeLayer(scene, site, blueprint, 12)
    first.update(0.5, 1, { x: 9999, z: 9999 })
    const moved = first.inhabitantPositions()[2]
    first.remember('theo', 'admired the new display')
    const snapshot = snapshotVenueAgents()
    const key = 'luxury-shopping-avenue:theo'
    expect(snapshot[key]?.memories).toContain('admired the new display')
    expect(snapshot[key]?.x).toBeCloseTo(moved.x, 3)
    first.dispose(scene)

    resetVenueAgentState()
    hydrateVenueAgents(snapshot)
    const second = new VenueLifeLayer(scene, site, blueprint, 12)
    const resumed = second.inhabitantPositions()[2]
    expect(resumed.x).toBeCloseTo(moved.x, 3)
    expect(resumed.z).toBeCloseTo(moved.z, 3)
    expect(second.memoryFor('theo')).toContain('admired the new display')
    second.dispose(scene)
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
