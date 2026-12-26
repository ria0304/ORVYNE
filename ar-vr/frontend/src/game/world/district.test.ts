import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'
import { buildDistrict } from './district'
import { DESTINATION_SITES, FACADE_WIDTH } from './destinations'

function build() {
  const scene = new THREE.Scene()
  const colliders: WallCollider[] = []
  const result = buildDistrict(scene, colliders, {
    roadMaterial: new THREE.MeshStandardMaterial(),
    litWindowMaterial: new THREE.MeshStandardMaterial(),
  })
  return { scene, colliders, result }
}

describe('city district builder', () => {
  it('builds one facade group per destination site', () => {
    const { result } = build()
    expect(result.siteGroups.size).toBe(24)
    for (const site of DESTINATION_SITES) {
      const group = result.siteGroups.get(site.destinationId)
      expect(group, site.destinationId).toBeTruthy()
      expect(group!.name).toContain(site.destinationId)
      expect(group!.children.length).toBeGreaterThan(5)
    }
  })

  it('leaves a collided-open door gap in every facade front wall', () => {
    const { colliders } = build()
    for (const site of DESTINATION_SITES) {
      // No collider segment should cross the door centre on the front line:
      // sample the midpoint of the entrance; segments along the frontage
      // must stop short of it on both sides.
      const along = Math.abs(site.outward.x) > 0.5
        ? { x: 0, z: 1 }
        : { x: 1, z: 0 }
      const crossings = colliders.filter(seg => {
        // Does the segment pass within 0.9m of the door centre?
        const dx = seg.bx - seg.ax
        const dz = seg.bz - seg.az
        const len2 = dx * dx + dz * dz
        const t = len2 === 0 ? 0 : Math.max(0, Math.min(1,
          ((site.entrance.x - seg.ax) * dx + (site.entrance.z - seg.az) * dz) / len2))
        const px = seg.ax + dx * t
        const pz = seg.az + dz * t
        return Math.hypot(site.entrance.x - px, site.entrance.z - pz) < 0.9
          && Math.abs((site.entrance.x - seg.ax) * along.x + (site.entrance.z - seg.az) * along.z) < FACADE_WIDTH
      })
      expect(crossings, site.destinationId).toHaveLength(0)
    }
  })

  it('adds plaza seats and closes the avenue ends with colliders', () => {
    const { colliders, result } = build()
    expect(result.seats.length).toBeGreaterThanOrEqual(3)
    // South-end cap front lines at z=13.5 spanning each avenue width
    // (avenue centres x=±48; two perimeter segments meeting at the centre).
    const covered = (x: number, z: number) => colliders.some(seg => {
      if (Math.abs(seg.az - z) > 0.6 || Math.abs(seg.bz - z) > 0.6) return false
      return x >= Math.min(seg.ax, seg.bx) - 0.01 && x <= Math.max(seg.ax, seg.bx) + 0.01
    })
    expect(covered(41, 13.5)).toBe(true)
    expect(covered(48, 13.5)).toBe(true)
    expect(covered(55, 13.5)).toBe(true)
    expect(covered(-41, 13.5)).toBe(true)
    expect(covered(-48, 13.5)).toBe(true)
    expect(covered(-55, 13.5)).toBe(true)
  })
})
