import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { LaneNpcLayer } from './laneNpcs'
import { LANE_PLACES } from './npcSchedule'

const step = (layer: LaneNpcLayer, hour: number, times: number) => {
  for (let i = 0; i < times; i++) layer.update(0.1, hour)
}

describe('LaneNpcLayer', () => {
  it('starts every neighbour at their scheduled morning place', () => {
    const layer = new LaneNpcLayer(10)
    const positions = layer.positions()
    expect(positions.length).toBeGreaterThanOrEqual(10)
    const ines = positions.find(p => p.id === 'ines')!
    // 10:00 is inside Ines's 09–18 Studio 12 segment.
    expect(ines.x).toBeCloseTo(LANE_PLACES.studio.x, 3)
    expect(ines.z).toBeCloseTo(LANE_PLACES.studio.z, 3)
    layer.dispose()
  })

  it('Pack 2: neighbours are dressed rigs, not bare figures', () => {
    const layer = new LaneNpcLayer(10)
    // Every walker's outfit group gained garment meshes from createAvatar.
    const walkers = (layer as unknown as { walkers: { presence: { mesh: THREE.Object3D } }[] }).walkers
    expect(walkers.length).toBeGreaterThan(0)
    for (const walker of walkers) {
      let outfitMeshes = 0
      walker.presence.mesh.traverse(obj => {
        if (obj.name === 'avatar-outfit') outfitMeshes = obj.children.length
      })
      expect(outfitMeshes, 'outfit pieces rendered').toBeGreaterThan(0)
    }
    layer.dispose()
  })

  it('walks neighbours toward their next scheduled place', () => {
    const layer = new LaneNpcLayer(10)
    const cafe = LANE_PLACES.cafe
    const before = layer.positions().find(p => p.id === 'ines')!
    const distBefore = Math.hypot(before.x - cafe.x, before.z - cafe.z)
    // 19:00 is Ines's café-tea segment; 20s of steps at 0.1s = 27m of walking.
    step(layer, 19, 200)
    const after = layer.positions().find(p => p.id === 'ines')!
    const distAfter = Math.hypot(after.x - cafe.x, after.z - cafe.z)
    expect(distAfter).toBeLessThan(distBefore)
    expect(distAfter).toBeLessThan(1)
    layer.dispose()
  })

  it('finds the nearest neighbour within talking range only', () => {
    const layer = new LaneNpcLayer(10)
    const near = layer.nearest(LANE_PLACES.studio.x, LANE_PLACES.studio.z, 3)
    expect(near?.npc.id).toBe('ines')
    expect(layer.nearest(40, 40, 3)).toBeNull()
    layer.dispose()
  })

  it('culls far neighbours on low-quality devices (LOD)', () => {
    const layer = new LaneNpcLayer(10)
    const walkers = (layer as unknown as { walkers: { presence: { mesh: THREE.Object3D } }[] }).walkers
    layer.update(0.1, 10, { x: 500, z: 500 }, 0, 'low')
    expect(walkers.every(walker => walker.presence.mesh.visible === false)).toBe(true)
    // Back in range they reappear and animate again.
    layer.update(0.1, 10, { x: LANE_PLACES.studio.x, z: LANE_PLACES.studio.z }, 0, 'high')
    expect(walkers.some(walker => walker.presence.mesh.visible)).toBe(true)
    layer.dispose()
  })

  it('Priority 5: Boutique keeper enters through the door, not the shopfront', () => {
    const layer = new LaneNpcLayer(10)
    // Start Petra on the street (10:00 she schedules the boutique) and walk
    // her through the morning: she must pass near the door x=-8 before
    // ending inside, so sample her path for a door-adjacent visit.
    const petra = (layer as unknown as {
      walkers: { npc: { id: string }; position: { x: number; z: number } }[]
    }).walkers.find(w => w.npc.id === 'petra')!
    petra.position.x = 4.6; petra.position.z = -6 // start her out on the street
    let viaDoor = false
    for (let i = 0; i < 200; i++) {
      layer.update(0.1, 10)
      if (Math.hypot(petra.position.x + 8.0, petra.position.z + 2) < 1.2) viaDoor = true
    }
    expect(viaDoor).toBe(true)
    expect(petra.position.x).toBeLessThan(-9)
    layer.dispose()
  })

  it('Priority 5: hears a relationship line when the bonded neighbour is near', () => {
    const layer = new LaneNpcLayer(10)
    const walkers = (layer as unknown as {
      walkers: { npc: { id: string }; position: { x: number; z: number } }[]
    }).walkers
    const ines = walkers.find(w => w.npc.id === 'ines')!
    const mara = walkers.find(w => w.npc.id === 'mara')!
    // Park both neighbours side by side mid-Lane, with the player there too.
    ines.position.x = 4.6; ines.position.z = -6
    mara.position.x = 5.2; mara.position.z = -6
    const bond = layer.heardBond('ines', 4.6, -6)
    expect(bond).toContain('Mara')
    layer.dispose()
  })

  it('reports an activity for a known neighbour and none for a stranger', () => {
    const layer = new LaneNpcLayer(10)
    expect(layer.activityOf('ines', 10)).toContain('Studio 12')
    expect(layer.activityOf('nobody', 10)).toBe('')
    layer.dispose()
  })
})
