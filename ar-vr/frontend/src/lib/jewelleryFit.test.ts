import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { buildGarmentMeshes } from './garmentFit'
import {
  assertJewelleryOwnership, earringSides, isJewellerySlot, jewelleryOwned, JEWELLERY_ATTACHMENTS,
} from './jewelleryFit'

const material = new THREE.MeshStandardMaterial({ color: 0xffd700 })

describe('jewelryFit: per-type attachment and ownership', () => {
  it('gives each jewellery slot its own attachment transform', () => {
    expect(JEWELLERY_ATTACHMENTS.ring.attach).toBe('arm-right')
    expect(JEWELLERY_ATTACHMENTS.ring.position).toEqual([0, -0.5, 0])
    expect(JEWELLERY_ATTACHMENTS.bracelet.position).toEqual([0, -0.4, 0])
    expect(JEWELLERY_ATTACHMENTS.earrings.position).toEqual([0, -0.03, 0])
    expect(JEWELLERY_ATTACHMENTS.necklace.position).toEqual([0, -0.06, 0.12])
    expect(JEWELLERY_ATTACHMENTS.watch.attach).toBe('arm-right')
    expect(JEWELLERY_ATTACHMENTS.watch.position).toEqual([0, -0.33, 0])
  })

  it('recognises jewellery slots', () => {
    expect(isJewellerySlot('ring')).toBe(true)
    expect(isJewellerySlot('earrings')).toBe(true)
    expect(isJewellerySlot('necklace')).toBe(true)
    expect(isJewellerySlot('bracelet')).toBe(true)
    expect(isJewellerySlot('watch')).toBe(true)
    expect(isJewellerySlot('top')).toBe(false)
  })

  it('earrings exist per side', () => {
    expect(earringSides()).toEqual([-1, 1])
  })

  it('ownership is required to wear jewellery', () => {
    expect(jewelleryOwned({ owned: true })).toBe(true)
    expect(jewelleryOwned({ ownership: 'gateway' })).toBe(true)
    expect(jewelleryOwned({})).toBe(false)
    expect(() => assertJewelleryOwnership({ owned: false })).toThrow(/not owned/)
  })
})

describe('jewelryFit: buildGarmentMeshes places each slot anatomically', () => {
  it('places ring and bracelet on the arm-right hand pivot', () => {
    const ring = buildGarmentMeshes('accessory', material, 0, 'ring')[0]
    expect(ring.userData.attach).toBe('arm-right')
    expect(ring.position.y).toBe(-0.5)
    const bracelet = buildGarmentMeshes('accessory', material, 0, 'bracelet')[0]
    expect(bracelet.userData.attach).toBe('arm-right')
    expect(bracelet.position.y).toBe(-0.4)
    const watch = buildGarmentMeshes('accessory', material, 0, 'watch')[0]
    expect(watch.userData.attach).toBe('arm-right')
    expect(watch.position.y).toBe(-0.33)
    expect(watch.children).toHaveLength(1)
  })

  it('places earrings on the head pivot, one per side', () => {
    const earrings = buildGarmentMeshes('accessory', material, 0, 'earrings')
    expect(earrings).toHaveLength(2)
    expect(earrings.map(m => m.position.x).sort((a, b) => a - b)).toEqual([-0.172, 0.172])
    expect(earrings.every(m => m.userData.attach === 'head')).toBe(true)
  })

  it('places the necklace at its head anchor', () => {
    const necklace = buildGarmentMeshes('accessory', material, 0, 'necklace')[0]
    expect(necklace.userData.attach).toBe('head')
    expect(necklace.position.y).toBe(-0.06)
    expect(necklace.position.z).toBe(0.12)
  })
})
