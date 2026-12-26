import { describe, it, expect, beforeEach, vi } from 'vitest'
import * as THREE from 'three'
import { buildCanonicalGarmentMesh, hasValidCanonicalAsset, ClothPhysics, applyClothPhysics, defaultClothPhysics } from '../lib/canonicalGarmentMesh'
import { Category, AvatarType } from '../types'

describe('Canonical Garment Mesh - buildCanonicalGarmentMesh', () => {
  const mockCanonicalAsset: Parameters<typeof buildCanonicalGarmentMesh>[0] = {
    url: 'test-garment.png',
    alphaMaskUrl: '/test/alpha-mask.png',
    category: 'top',
    boundingBox: { x: 0, y: 0, width: 512, height: 512 },
    bounding_box: { x: 0, y: 0, width: 512, height: 512 },
    contours: [],
    extractionConfidence: 0.95,
    extractionWarnings: [],
  }

  const mockOptions: Parameters<typeof buildCanonicalGarmentMesh>[1] = {
    proportions: {
      shoulderW: 0.43,
      shoulderD: 0.05,
      bustW: 0.36,
      bustD: 0.30,
      waistW: 0.27,
      waistD: 0.25,
      hipW: 0.38,
      hipD: 0.36,
      neckR: 0.056,
    },
    bodyLandmarks: {
      hipY: 0.82,
      waistY: 1.05,
      chestY: 1.24,
      necklineSquareY: 1.34,
      shoulderY: 1.38,
      neckBaseY: 1.45,
      skirtHemY: 0.36,
    },
    category: 'top',
    avatarType: 'feminine',
    scale: 1.0,
  }

  it('returns null when no alpha mask URL', async () => {
    const assetWithoutMask = {
      ...mockCanonicalAsset,
      alphaMaskUrl: undefined,
    } as Parameters<typeof buildCanonicalGarmentMesh>[0]
    const result = await buildCanonicalGarmentMesh(assetWithoutMask, mockOptions)
    expect(result).toBeNull()
  })

  it('returns null when alpha mask has no valid pixels', async () => {
    const assetWithEmptyMask = {
      ...mockCanonicalAsset,
      alphaMaskUrl: '/test/empty-mask.png',
    } as Parameters<typeof buildCanonicalGarmentMesh>[0]
    const result = await buildCanonicalGarmentMesh(assetWithEmptyMask, mockOptions)
    expect(result).toBeNull()
  })

  it('returns a BufferGeometry when alpha mask has valid pixels', async () => {
    // Create a simple test alpha mask with a rectangular patch
    const canvas = document.createElement('canvas')
    canvas.width = 64
    canvas.height = 64
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = 'rgba(255, 255, 255, 0.5)'
    ctx.fillRect(10, 10, 44, 44) // semi-transparent patch

    const testAsset = {
      ...mockCanonicalAsset,
      alphaMaskUrl: canvas.toDataURL(),
    } as Parameters<typeof buildCanonicalGarmentMesh>[0]

    const result = await buildCanonicalGarmentMesh(testAsset, mockOptions)
    expect(result).not.toBeNull()
    if (result) {
      expect(result).toBeInstanceOf(THREE.BufferGeometry)
      expect(result.attributes).toHaveProperty('position')
      expect(result.attributes).toHaveProperty('uv')
      expect(result.attributes).toHaveProperty('index')
    }
  })

  it('hasValidCanonicalAsset returns true when asset has alpha mask URL', () => {
    expect(hasValidCanonicalAsset(mockCanonicalAsset)).toBe(true)
  })

  it('hasValidCanonicalAsset returns false when asset has no alpha mask URL', () => {
    expect(hasValidCanonicalAsset({} as any)).toBe(false)
  })
})

describe('Canonical Garment Mesh - ClothPhysics', () => {
  it('has default physics values', () => {
    expect(defaultClothPhysics).toEqual({
      velocityY: new Float32Array([0]),
      damping: 0.95,
      stiffness: 0.7,
    })
  })

  it('applyClothPhysics updates vertex Y positions with gravity and damping', () => {
    const positions = new Float32Array([
      0, 0, 0, // vertex 0: Y=0
      0, -1, 0, // vertex 1: Y=-1
      0, -2, 0, // vertex 2: Y=-2
    ])
    const physics: ClothPhysics = {
      ...defaultClothPhysics,
      velocityY: new Float32Array([0.1, 0.1, 0.1]),
    }

    applyClothPhysics(positions, physics)

    // Y should have changed due to gravity + damping
    expect(positions[1]).not.toBe(-1)
    expect(positions[2]).not.toBe(-2)
    // Y should have increased (gravity pulled down, but velocity was already negative)
    // Actually with velocityY starting at 0.1 and damping 0.95, it should decrease in magnitude
    expect(positions[1]).toBeGreaterThan(-1) // moving up toward floor
  })

  it('applyClothPhysics bounces at floor', () => {
    const positions = new Float32Array([
      0, -2.5, 0, // vertex below floor
      0, -1, 0,
    ])
    const physics: ClothPhysics = {
      ...defaultClothPhysics,
      velocityY: new Float32Array([-0.5, -0.5]), // moving down fast
    }

    applyClothPhysics(positions, physics)

    // Should have bounced at floor -2
    expect(positions[1]).toBeGreaterThan(-2.5) // moved up from -2.5
    expect(positions[1]).toBeLessThan(-1) // but still below -1 (didn't fully recover)
  })
})