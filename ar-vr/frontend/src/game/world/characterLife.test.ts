import { describe, expect, it } from 'vitest'
import { clampPreviewScale, lookAngles, wrapAngle } from './characterLife'

describe('characterLife look-at (F2.2)', () => {
  it('wraps angles across the ±PI seam the short way', () => {
    expect(wrapAngle(Math.PI * 1.9)).toBeCloseTo(-Math.PI * 0.1)
    expect(wrapAngle(-Math.PI * 1.9)).toBeCloseTo(Math.PI * 0.1)
    expect(wrapAngle(0.3)).toBeCloseTo(0.3)
    expect(wrapAngle(Number.NaN)).toBe(0)
  })

  it('looks straight ahead with zero angles', () => {
    // Facing heading 0 means looking along +Z.
    const angles = lookAngles(0, 0, 0, 1.5, 0, 3, 1.5)
    expect(angles.yaw).toBeCloseTo(0)
    expect(angles.pitch).toBeCloseTo(0)
  })

  it('turns right toward a target on the right and clamps at 35 degrees', () => {
    const side = lookAngles(0, 0, 0, 1.5, 3, 0.2, 1.5)
    expect(side.yaw).toBeGreaterThan(0.5)
    const behind = lookAngles(0, 0, 0, 1.5, 0, -5, 1.5)
    expect(Math.abs(behind.yaw)).toBeCloseTo(0.61) // clamped, never a full spin
  })

  it('pitches up to a higher target and down to a lower one', () => {
    expect(lookAngles(0, 0, 0, 1.5, 0, 1, 2.5).pitch).toBeGreaterThan(0.3)
    expect(lookAngles(0, 0, 0, 1.5, 0, 1, 0.5).pitch).toBeLessThan(-0.3)
  })

  it('respects the facing heading (figure turned 90 degrees)', () => {
    // Facing +X (theta = PI/2); target also along +X is straight ahead.
    const angles = lookAngles(Math.PI / 2, 0, 0, 1.5, 4, 0, 1.5)
    expect(angles.yaw).toBeCloseTo(0)
  })

  it('returns zero angles for a coincident target', () => {
    expect(lookAngles(1, 2, 3, 1.5, 2, 3, 1.5)).toEqual({ yaw: 0, pitch: 0 })
  })
})

describe('preview scale clamps (F2.2, device-local)', () => {
  it('clamps height/build to slider ranges', () => {
    expect(clampPreviewScale(2, 0.2)).toEqual({ height: 1.1, build: 0.85 })
    expect(clampPreviewScale(0.5, 3)).toEqual({ height: 0.9, build: 1.25 })
    expect(clampPreviewScale(1.02, 1.1)).toEqual({ height: 1.02, build: 1.1 })
  })

  it('falls back to 1 for missing or non-finite values', () => {
    expect(clampPreviewScale(undefined, 'x')).toEqual({ height: 1, build: 1 })
    expect(clampPreviewScale(Number.NaN, null)).toEqual({ height: 1, build: 1 })
  })
})
