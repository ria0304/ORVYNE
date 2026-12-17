import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import type { WallCollider } from '../../lib/collision'
import { buildFurnitureMesh, buildPetMesh, buildSkyline, buildStreetBase, buildStreetProps, planToWorld } from './props'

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
    // R2 A2: blocks instanced too (was 28 box meshes) — windows + blocks = 2.
    expect(instanced).toBe(2)
  })

  it('is deterministic: a second props build adds the same colliders', () => {
    const first: WallCollider[] = []
    const second: WallCollider[] = []
    buildStreetProps(new THREE.Scene(), first)
    buildStreetProps(new THREE.Scene(), second)
    expect(second).toEqual(first)
  })
})


describe('home furniture + plan mapping (Pack 6)', () => {
  it('maps plan corners into the house footprint', () => {
    expect(planToWorld(0, 0)).toEqual({ x: -4.6, z: 2.4 })
    expect(planToWorld(10, 8).x).toBeCloseTo(4.6)
    expect(planToWorld(10, 8).z).toBeCloseTo(19.6)
    expect(planToWorld(99, -3)).toEqual({ x: 4.6, z: 2.4 })
  })

  it('builds a mesh per furniture kind', () => {
    for (const kind of ['sofa', 'table', 'lamp', 'plant', 'wardrobe', 'mystery']) {
      const mesh = buildFurnitureMesh(kind, '#7a1f2b')
      expect(mesh.name).toBe(`furniture-${kind}`)
      let count = 0
      mesh.traverse(obj => { if (obj instanceof THREE.Mesh) count++ })
      expect(count).toBeGreaterThan(0)
    }
  })
})

describe('shared prop resources', () => {
  it('reuses one material across repeated props instead of allocating per mesh', () => {
    const first = buildPetMesh('cat', '#c9a96e', 'collar')
    const second = buildPetMesh('cat', '#c9a96e', 'collar')
    const materialOf = (group: THREE.Group) => (group.children[0] as THREE.Mesh).material
    expect(materialOf(first)).toBe(materialOf(second))
  })
})
