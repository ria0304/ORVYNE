import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import type { WallCollider } from '../../lib/collision'
import { FRONT_X, buildNeighbourhood } from './neighbourhood'

describe('buildNeighbourhood', () => {
  it('builds both sides of the Lane with a collider per lot front', () => {
    const scene = new THREE.Scene()
    const colliders: WallCollider[] = []
    const { litWindowMaterial } = buildNeighbourhood(scene, colliders)

    // 4 lots per side, one front-face collider each.
    expect(colliders).toHaveLength(8)
    for (const collider of colliders) {
      expect(Math.abs(collider.ax)).toBeCloseTo(FRONT_X - 0.15, 3)
      expect(Math.abs(collider.bx)).toBeCloseTo(FRONT_X - 0.15, 3)
      expect(collider.bz).toBeGreaterThan(collider.az)
    }
    // Real geometry was added and windows start dim (daytime).
    expect(scene.children.length).toBeGreaterThan(40)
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
