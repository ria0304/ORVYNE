import { describe, expect, it } from 'vitest'
import { distanceAttenuation, spatialGain, spatialPan } from './audio'

const origin = { x: 0, y: 0, z: 0 }

describe('spatialPan', () => {
  it('centres a source directly ahead and behind', () => {
    expect(spatialPan({ position: origin, yaw: 0 }, { x: 0, y: 0, z: -5 })).toBeCloseTo(0)
    expect(spatialPan({ position: origin, yaw: 0 }, { x: 0, y: 0, z: 5 })).toBeCloseTo(0)
  })

  it('pans to the right for a source on the right when facing -Z', () => {
    expect(spatialPan({ position: origin, yaw: 0 }, { x: 5, y: 0, z: 0 })).toBeCloseTo(1)
    expect(spatialPan({ position: origin, yaw: 0 }, { x: -5, y: 0, z: 0 })).toBeCloseTo(-1)
  })

  it('follows the listener yaw', () => {
    // Facing +X (yaw = -PI/2 makes the forward vector +X): a -Z source is to the left.
    const yaw = -Math.PI / 2
    expect(spatialPan({ position: origin, yaw }, { x: 5, y: 0, z: 0 })).toBeCloseTo(0)
    expect(spatialPan({ position: origin, yaw }, { x: 0, y: 0, z: -5 })).toBeCloseTo(-1)
  })

  it('returns centre for a coincident source', () => {
    expect(spatialPan({ position: origin, yaw: 0.7 }, origin)).toBe(0)
  })

  it('never exceeds the stereo range', () => {
    const pan = spatialPan({ position: origin, yaw: 1.2 }, { x: 3, y: 9, z: 4 })
    expect(pan).toBeGreaterThanOrEqual(-1)
    expect(pan).toBeLessThanOrEqual(1)
  })
})

describe('distanceAttenuation', () => {
  it('is full within the reference distance and silent beyond the maximum', () => {
    expect(distanceAttenuation(0)).toBe(1)
    expect(distanceAttenuation(1.5, { refDistance: 2, maxDistance: 40 })).toBeGreaterThan(0.9)
    expect(distanceAttenuation(40, { maxDistance: 40 })).toBe(0)
    expect(distanceAttenuation(100)).toBe(0)
  })

  it('falls off monotonically with distance', () => {
    const near = distanceAttenuation(3)
    const mid = distanceAttenuation(12)
    const far = distanceAttenuation(30)
    expect(near).toBeGreaterThan(mid)
    expect(mid).toBeGreaterThan(far)
    expect(far).toBeGreaterThan(0)
  })

  it('treats non-finite distances as full volume', () => {
    expect(distanceAttenuation(Number.NaN)).toBe(1)
  })
})

describe('spatialGain', () => {
  it('scales the base volume by distance in 3D', () => {
    const listener = { position: origin, yaw: 0 }
    expect(spatialGain(0.5, listener, { x: 0, y: 0, z: -1 })).toBeCloseTo(0.5 * distanceAttenuation(1))
    expect(spatialGain(0.5, listener, { x: 0, y: 0, z: -100 })).toBe(0)
    expect(spatialGain(2, listener, origin)).toBeLessThanOrEqual(1)
  })
})
