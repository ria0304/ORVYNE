import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import type { WallCollider } from '../../lib/collision'
import { buildSkyline, buildStreetBase, buildStreetProps } from './props'

describe('street props (Pack 2, F2.3)', () => {
  it('builds the street base with a wettable road material and lamps', () => {
    const scene = new THREE.Scene()
    const { roadMaterial } = buildStreetBase(scene)
    expect(roadMaterial.color.getHex()).toBe(0x323947)
    let lights = 0
    scene.traverse(obj => { if (obj instanceof THREE.PointLight) lights++ })
    // Alternate lamps only: 5 positions per side, every other lamp lit.
    expect(lights).toBe(5)
  })

  it('adds foreground props with colliders and rain puddles at opacity 0', () => {
    const scene = new THREE.Scene()
    const colliders: WallCollider[] = []
    const { puddleMaterial } = buildStreetProps(scene, colliders)
    expect(puddleMaterial.opacity).toBe(0)
    // café tables (2 segs × 3) + planters (4) + bins (2) + bicycle (1)
    expect(colliders.length).toBeGreaterThanOrEqual(13)
    const group = scene.getObjectByName('lane-props')
    expect(group).toBeTruthy()
    let meshes = 0
    group?.traverse(obj => { if (obj instanceof THREE.Mesh) meshes++ })
    expect(meshes).toBeGreaterThan(30)
  })

  it('builds a deterministic skyline with instanced lit windows', () => {
    const scene = new THREE.Scene()
    const lit = new THREE.MeshStandardMaterial({ color: 0xffd79b, emissive: 0xffbe78, emissiveIntensity: 0.2 })
    buildSkyline(scene, lit)
    const group = scene.getObjectByName('lane-skyline')
    expect(group).toBeTruthy()
    let instanced = 0
    group?.traverse(obj => { if (obj instanceof THREE.InstancedMesh) instanced++ })
    expect(instanced).toBe(1)
  })

  it('is deterministic: a second props build adds the same colliders', () => {
    const first: WallCollider[] = []
    const second: WallCollider[] = []
    buildStreetProps(new THREE.Scene(), first)
    buildStreetProps(new THREE.Scene(), second)
    expect(second).toEqual(first)
  })
})
