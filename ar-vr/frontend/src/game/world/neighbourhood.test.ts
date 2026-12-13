import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import type { WallCollider } from '../../lib/collision'
import { FRONT_X, buildNeighbourhood } from './neighbourhood'

describe('buildNeighbourhood', () => {
  it('builds both sides of the Lane with a collider per lot front', () => {
    const scene = new THREE.Scene()
    const colliders: WallCollider[] = []
    const { litWindowMaterial } = buildNeighbourhood(scene, colliders)

    // 4 lots per side, one front-face collider each. (Trees, planters and
    // benches gained their own prop colliders in later work, so filter to
    // the lot fronts at |x| = FRONT_X - 0.15.)
    const fronts = colliders.filter(c =>
      Math.abs(Math.abs(c.ax) - (FRONT_X - 0.15)) < 0.01 &&
      Math.abs(Math.abs(c.bx) - (FRONT_X - 0.15)) < 0.01)
    expect(fronts.length).toBeGreaterThanOrEqual(8)  // 8 solid lots + boutique front segments
    expect(colliders.length).toBeGreaterThanOrEqual(8)
    for (const collider of fronts) {
      expect(collider.bz).toBeGreaterThan(collider.az)
    }
    // Real geometry was added and windows start dim (daytime).
    expect(scene.children.length).toBeGreaterThan(40)
    // Pack 2: hip roofs are 4-sided cones - at least the non-flat lots have them.
    let cones = 0
    scene.traverse(obj => {
      if (obj instanceof THREE.Mesh && obj.geometry instanceof THREE.ConeGeometry) cones++
    })
    expect(cones).toBeGreaterThan(0)
    expect(cones).toBeLessThanOrEqual(8)
    expect(litWindowMaterial.emissiveIntensity).toBeGreaterThanOrEqual(0)
    expect(litWindowMaterial.emissiveIntensity).toBeLessThan(0.5)
  })

  it('is deterministic: a second build adds the same collider set', () => {
    const first: WallCollider[] = []
    const second: WallCollider[] = []
    buildNeighbourhood(new THREE.Scene(), first)
    buildNeighbourhood(new THREE.Scene(), second)
    expect(second).toEqual(first)
  })
})
