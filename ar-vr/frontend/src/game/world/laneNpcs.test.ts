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
    expect(positions).toHaveLength(5)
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

  it('reports an activity for a known neighbour and none for a stranger', () => {
    const layer = new LaneNpcLayer(10)
    expect(layer.activityOf('ines', 10)).toContain('Studio 12')
    expect(layer.activityOf('nobody', 10)).toBe('')
    layer.dispose()
  })
})
