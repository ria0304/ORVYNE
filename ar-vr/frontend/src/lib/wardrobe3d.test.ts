import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { placeWardrobeUnit, type WardrobeUnit } from './wardrobe3d'

const unit = (): WardrobeUnit => ({
  group: new THREE.Group(),
  width: 3.2,
  depth: 0.8,
  hanging: 0,
  onShelf: 0,
  select: () => undefined,
  dispose: () => undefined,
})
const room = {
  center: { x: 3, z: 2 },
  width: 6,
  depth: 4,
}

describe('placeWardrobeUnit', () => {
  it('uses the back wall when it has no opening', () => {
    const wardrobe = unit()
    const collider = placeWardrobeUnit(wardrobe, room)
    expect(wardrobe.group.position.x).toBeCloseTo(3)
    expect(wardrobe.group.position.z).toBeCloseTo(0.12)
    expect(wardrobe.group.rotation.y).toBe(0)
    expect(collider.az).toBeCloseTo(0.94)
  })

  it('moves to a solid wall instead of blocking a doorway', () => {
    const wardrobe = unit()
    const collider = placeWardrobeUnit(wardrobe, room, 0.12, [{ center: { x: 3, z: 0 } }])
    expect(wardrobe.group.position.z).toBeCloseTo(3.88)
    expect(wardrobe.group.position.x).toBeCloseTo(3)
    expect(wardrobe.group.rotation.y).toBeCloseTo(Math.PI)
    expect(collider.az).toBeCloseTo(3.06)
  })

  it('falls back to the back wall when every wall is narrow or open', () => {
    const wardrobe = unit()
    const collider = placeWardrobeUnit(wardrobe, { center: { x: 3, z: 2 }, width: 3, depth: 4 }, 0.12, [
      { center: { x: 3, z: 0 } },
      { center: { x: 3, z: 4 } },
      { center: { x: 1.5, z: 2 } },
      { center: { x: 4.5, z: 2 } },
    ])
    expect(wardrobe.group.position.z).toBeCloseTo(0.12)
    expect(collider.az).toBeCloseTo(0.94)
  })
})
