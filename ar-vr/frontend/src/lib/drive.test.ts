import { describe, expect, it } from 'vitest'
import { BASE_FOV, chaseCameraPose, engineTone, shakeAmplitude, speedFov } from './drive'

describe('drive helpers', () => {
  it('widens FOV with speed but never past the cap, and ignores bad input', () => {
    expect(speedFov(0)).toBe(BASE_FOV)
    expect(speedFov(15)).toBeGreaterThan(BASE_FOV)
    expect(speedFov(500)).toBeLessThanOrEqual(BASE_FOV + 22 + 1e-9)
    expect(speedFov(-20)).toBe(speedFov(20))
    expect(speedFov(Number.NaN)).toBe(BASE_FOV)
  })

  it('places the chase camera behind the car along its heading', () => {
    // yaw 0 drives toward -Z, so the camera must sit at +Z of the car and above ground.
    const still = chaseCameraPose({ x: 10, z: 20 }, 0, 0)
    expect(still.position.x).toBeCloseTo(10)
    expect(still.position.z).toBeGreaterThan(20)
    expect(still.position.y).toBeGreaterThan(2)
    expect(still.target.z).toBeLessThan(20)
    // yaw -90deg drives toward +X, camera trails at -X.
    const east = chaseCameraPose({ x: 0, z: 0 }, -Math.PI / 2, 0)
    expect(east.position.x).toBeLessThan(0)
    expect(east.target.x).toBeGreaterThan(0)
  })

  it('pulls the camera back further at speed', () => {
    const slow = chaseCameraPose({ x: 0, z: 0 }, 0, 2)
    const fast = chaseCameraPose({ x: 0, z: 0 }, 0, 28)
    expect(fast.position.z).toBeGreaterThan(slow.position.z)
  })

  it('raises engine pitch within a gear and drops it on upshift', () => {
    const a = engineTone(5.5, true)
    const b = engineTone(5.9, true)
    expect(b.frequency).toBeGreaterThan(a.frequency)
    const beforeShift = engineTone(5.99, true)
    const afterShift = engineTone(6.05, true)
    expect(afterShift.gear).toBe(beforeShift.gear + 1)
    expect(afterShift.frequency).toBeLessThan(beforeShift.frequency)
    expect(engineTone(0, false).gain).toBeLessThan(engineTone(10, true).gain)
  })

  it('only shakes the camera at high speed', () => {
    expect(shakeAmplitude(5)).toBe(0)
    expect(shakeAmplitude(30)).toBeGreaterThan(0)
  })
})
