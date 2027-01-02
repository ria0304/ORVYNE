import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import {
  DEFAULT_XR_COMFORT,
  TELEPORT_MAX_DISTANCE,
  recentreRig,
  teleportArc,
  vignetteStrength,
  xrFoveation,
  xrFramebufferScale,
} from './xrComfort'

describe('teleportArc', () => {
  it('lands on the floor for a forward throw and respects the distance limit', () => {
    const result = teleportArc(new THREE.Vector3(0, 1.6, 0), new THREE.Vector3(0, 0, -1))
    expect(result.landing).not.toBeNull()
    expect(result.landing!.y).toBeCloseTo(0, 6)
    const distance = Math.hypot(result.landing!.x, result.landing!.z)
    expect(distance).toBeLessThanOrEqual(TELEPORT_MAX_DISTANCE)
    expect(result.points.length).toBeGreaterThan(2)
  })

  it('returns no landing when the ray points at the sky', () => {
    const result = teleportArc(new THREE.Vector3(0, 1.6, 0), new THREE.Vector3(0, 1, 0))
    expect(result.landing).toBeNull()
  })

  it('honours a raised floor and reuses its output object', () => {
    const out = { points: [], landing: null }
    const result = teleportArc(new THREE.Vector3(0, 1.6, 0), new THREE.Vector3(0, 0, -1), 0.9, out)
    expect(result).toBe(out)
    expect(result.landing?.y).toBeCloseTo(0.9, 6)
  })
})

describe('recentreRig', () => {
  it('moves the rig so the tracked head sits over the player position', () => {
    const result = recentreRig({
      rigPosition: new THREE.Vector3(2, 0, 3),
      rigYaw: Math.PI / 2,
      headPosition: new THREE.Vector3(1, 1.7, 0),
      headYaw: 0.2,
    })
    // Head offset (1, 0) rotated by 90 degrees is (0, -1): rig must move by (0, 1).
    expect(result.position.x).toBeCloseTo(2, 5)
    expect(result.position.z).toBeCloseTo(4, 5)
    expect(result.yaw).toBeCloseTo(Math.PI / 2 - 0.2, 5)
  })
})

describe('vignetteStrength', () => {
  it('is zero when disabled and grows with speed', () => {
    expect(vignetteStrength(2, false)).toBe(0)
    expect(vignetteStrength(0, true)).toBe(0)
    expect(vignetteStrength(1, true)).toBeGreaterThan(0)
    expect(vignetteStrength(10, true)).toBeLessThanOrEqual(0.55)
  })
})

describe('XR renderer scaling', () => {
  it('trades resolution for stability on lower quality levels', () => {
    expect(xrFramebufferScale('high')).toBe(1)
    expect(xrFramebufferScale('balanced')).toBeLessThan(xrFramebufferScale('high'))
    expect(xrFramebufferScale('low')).toBeLessThan(xrFramebufferScale('balanced'))
    expect(xrFoveation('high')).toBeLessThan(xrFoveation('low'))
  })

  it('defaults to smooth locomotion with comfort turning', () => {
    expect(DEFAULT_XR_COMFORT.locomotion).toBe('smooth')
    expect(DEFAULT_XR_COMFORT.snapTurn).toBe(true)
    expect(DEFAULT_XR_COMFORT.motionVignette).toBe(true)
  })
})
