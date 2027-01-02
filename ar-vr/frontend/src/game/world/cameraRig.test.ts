import { describe, expect, it } from 'vitest'
import {
  dampFactor, firstPersonPose, followPose, fovForSpeed, photoPose, segmentHitT,
} from './cameraRig'

const player = { x: 0, y: 0, z: 9, yaw: 0, pitch: 0 }

describe('follow pose (F4.1)', () => {
  it('sits 4.35m behind the player on foot at yaw 0', () => {
    const pose = followPose({ player, driving: false, sitting: false, seatYaw: 0, colliders: [] })
    expect(pose.position.z).toBeCloseTo(13.35)
    expect(pose.position.y).toBeGreaterThan(1.15)
    expect(pose.look.z).toBeCloseTo(9)
  })

  it('uses the longer chase boom while driving', () => {
    const pose = followPose({ player, driving: true, sitting: false, seatYaw: 0, colliders: [] })
    expect(pose.position.z).toBeCloseTo(16.6)
  })

  it('clamps against a wall between head and camera', () => {
    const wall = [{ ax: -5, az: 11, bx: 5, bz: 11 }]
    expect(segmentHitT({ x: 0, y: 1.25, z: 9 }, { x: 0, y: 2.15, z: 13.35 }, wall)).toBeLessThan(1)
    const pose = followPose({ player, driving: false, sitting: false, seatYaw: 0, colliders: wall })
    expect(pose.position.z).toBeLessThan(11)
    expect(pose.position.z).toBeGreaterThan(9)
  })

  it('seated pose swings to the front side', () => {
    const pose = followPose({ player, driving: false, sitting: true, seatYaw: Math.PI / 2, colliders: [] })
    // seatYaw PI/2: forward = (-1, 0); camera in front-right of the sitter.
    expect(pose.position.x).toBeLessThan(player.x)
  })
})

describe('fov + damp + first person + photo', () => {
  it('widens FOV with speed and while driving', () => {
    expect(fovForSpeed(0, false)).toBe(58)
    expect(fovForSpeed(7, false)).toBeGreaterThan(58)
    expect(fovForSpeed(12, true)).toBeGreaterThan(fovForSpeed(4, true))
    expect(fovForSpeed(99, true)).toBeLessThanOrEqual(71)
  })

  it('dampFactor is frame-rate independent and safe', () => {
    expect(dampFactor(0.016, 8)).toBeCloseTo(1 - Math.exp(-0.128), 5)
    expect(dampFactor(Number.NaN, 8)).toBe(0)
    expect(dampFactor(0.016, 8)).toBeLessThan(dampFactor(0.05, 8))
  })

  it('first-person pose sits at eye height and looks along facing', () => {
    const pose = firstPersonPose(player, 0, false)
    expect(pose.position.y).toBeCloseTo(1.58)
    expect(pose.look.z).toBeLessThan(pose.position.z) // forward is -Z at yaw 0
    const bobbed = firstPersonPose(player, Math.PI / 4, true)
    expect(bobbed.position.y).toBeGreaterThan(pose.position.y)
  })

  it('photo pose orbits at the requested distance with clamped pitch', () => {
    const pose = photoPose({ x: 0, y: 1.2, z: 0 }, 0, 0.4, 5)
    const dist = Math.hypot(pose.position.x, pose.position.y - 1.2, pose.position.z)
    expect(dist).toBeCloseTo(5)
    expect(pose.look).toEqual({ x: 0, y: 1.2, z: 0 })
  })
})
