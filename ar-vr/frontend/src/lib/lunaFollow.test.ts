import { describe, expect, it } from 'vitest'
import type { WallCollider } from './collision'
import { segmentBlocker } from './navGrid'
import {
  LUNA_FOLLOW_DISTANCE, LUNA_FOLLOW_SPEED, LUNA_RADIUS, LUNA_RECOVERY_DISTANCE,
  followTarget, planLunaPath, recoverySpot, stepLunaFollow,
} from './lunaFollow'

const wall = (ax: number, az: number, bx: number, bz: number, r = 0.12): WallCollider => ({ ax, az, bx, bz, r })

const run = (frames: number, input: Parameters<typeof stepLunaFollow>[0]) => {
  let state = { ...input }
  let last = stepLunaFollow(state)
  for (let i = 0; i < frames; i++) {
    last = stepLunaFollow({ ...state, stuckSeconds: last.stuckSeconds })
    state = { ...state, position: last.position }
  }
  return last
}

describe('followTarget', () => {
  it('stays beside and behind the owner for any facing', () => {
    const a = followTarget({ x: 10, z: -4, yaw: 0 })
    expect(a.x).toBeGreaterThan(10)
    expect(a.z).toBeGreaterThan(-4) // yaw 0 faces -Z, so behind is +Z

    const b = followTarget({ x: 10, z: -4, yaw: Math.PI })
    expect(b.x).toBeLessThan(10)
    expect(b.z).toBeLessThan(-4)

    // Offset length is constant regardless of facing.
    expect(Math.hypot(a.x - 10, a.z + 4)).toBeCloseTo(Math.hypot(b.x - 10, b.z + 4))
  })
})

describe('stepLunaFollow', () => {
  it('approaches a nearby owner in open space', () => {
    const result = run(200, { position: { x: 0, z: 0 }, target: { x: 0, z: 8 }, colliders: [], dt: 1 / 60 })
    expect(result.distance).toBeLessThanOrEqual(LUNA_FOLLOW_DISTANCE + 0.05)
  })

  it('does not move when already within the comfortable distance', () => {
    const result = stepLunaFollow({ position: { x: 0, z: 0 }, target: { x: 0.5, z: 0 }, colliders: [], dt: 0.1 })
    expect(result.moved).toBe(0)
    expect(result.arrived).toBe(true)
  })

  it('moves closer when summoned even inside the normal stop distance', () => {
    const idle = stepLunaFollow({ position: { x: 0, z: 0 }, target: { x: 1.0, z: 0 }, colliders: [], dt: 0.1 })
    expect(idle.moved).toBe(0)
    const summoned = stepLunaFollow({ position: { x: 0, z: 0 }, target: { x: 1.0, z: 0 }, colliders: [], dt: 0.1, summoned: true })
    expect(summoned.moved).toBeGreaterThan(0)
  })

  it('never penetrates a wall between Luna and the owner', () => {
    const blockers = [wall(-5, 1, 5, 1)]
    let position = { x: 0, z: 0 }
    let stuck = 0
    for (let i = 0; i < 400; i++) {
      const result = stepLunaFollow({ position, target: { x: 0, z: 3 }, colliders: blockers, dt: 1 / 60, stuckSeconds: stuck })
      stuck = result.stuckSeconds
      position = result.position
      if (position.z > 1 && Math.abs(position.x) < 5) {
        expect(position.z).toBeGreaterThanOrEqual(1 + LUNA_RADIUS + 0.12 - 0.03)
      }
    }
  })

  it('recovers next to the owner when left far behind', () => {
    const target = { x: LUNA_RECOVERY_DISTANCE + 12, z: 0 }
    const result = stepLunaFollow({ position: { x: 0, z: 0 }, target, colliders: [], dt: 1 / 60 })
    expect(result.recovered).toBe(true)
    expect(Math.hypot(target.x - result.position.x, target.z - result.position.z)).toBeLessThan(3)
  })

  it('recovers after being sealed in and stuck', () => {
    const box = [wall(-1, -1, 1, -1), wall(1, -1, 1, 1), wall(1, 1, -1, 1), wall(-1, 1, -1, -1)]
    const target = { x: 6, z: 0 }
    let position = { x: 0, z: 0 }
    let stuck = 0
    let recovered = false
    for (let i = 0; i < 120 && !recovered; i++) {
      const result = stepLunaFollow({ position, target, colliders: box, dt: 1 / 30, stuckSeconds: stuck })
      recovered = result.recovered
      stuck = result.stuckSeconds
      position = result.position
    }
    expect(recovered).toBe(true)
    expect(Math.hypot(target.x - position.x, target.z - position.z)).toBeLessThan(3)
  })

  it('does not recover while making normal progress', () => {
    let position = { x: 0, z: 0 }
    let stuck = 0
    for (let i = 0; i < 30; i++) {
      const result = stepLunaFollow({ position, target: { x: 2, z: 0 }, colliders: [], dt: 1 / 60, stuckSeconds: stuck })
      expect(result.recovered).toBe(false)
      position = result.position
      stuck = result.stuckSeconds
    }
  })

  it('clamps large frame times so a tab-switch spike cannot teleport her', () => {
    const result = stepLunaFollow({ position: { x: 0, z: 0 }, target: { x: 40, z: 0 }, colliders: [], dt: 30 })
    // A huge dt is first clamped, then the far distance triggers an explicit recovery.
    expect(result.recovered).toBe(true)
    const normal = stepLunaFollow({ position: { x: 0, z: 0 }, target: { x: 5, z: 0 }, colliders: [], dt: 30 })
    expect(normal.moved).toBeLessThanOrEqual(LUNA_FOLLOW_SPEED * 0.1 + 1e-6)
  })
})

describe('planLunaPath', () => {
  const blocked = [wall(0, -3, 0, 3)]

  it('returns null when the owner is already in a straight line', () => {
    expect(planLunaPath({ x: -5, z: 5 }, { x: 5, z: 5 }, blocked)).toBeNull()
    expect(planLunaPath({ x: 0, z: 0 }, { x: 2, z: 0 }, [])).toBeNull()
  })

  it('routes around a wall that blocks the direct line', () => {
    const from = { x: -5, z: 0 }
    const to = { x: 5, z: 0 }
    const path = planLunaPath(from, to, blocked)
    expect(path).toBeTruthy()
    expect(path?.[path.length - 1]).toEqual(to)
    // Every leg stays clear of the wall by Luna's own body radius.
    let anchor = from
    for (const point of path ?? []) {
      expect(segmentBlocker(anchor, point, blocked, LUNA_RADIUS + 0.05)).toBeNull()
      anchor = point
    }
  })

  it('follows a planned path around a wall to reach the owner', () => {
    let position = { x: -5, z: 0 }
    let path = planLunaPath(position, { x: 5, z: 0 }, blocked)
    let stuckSeconds = 0
    for (let frame = 0; frame < 600; frame++) {
      const result = stepLunaFollow({
        position,
        target: { x: 5, z: 0 },
        colliders: blocked,
        dt: 1 / 60,
        stuckSeconds,
        path: path ?? undefined,
        maxSpeed: 4,
      })
      position = result.position
      stuckSeconds = result.stuckSeconds
      if (path && result.pathConsumed > 0) path = path.slice(result.pathConsumed)
      if (result.recovered) path = planLunaPath(position, { x: 5, z: 0 }, blocked)
    }
    expect(Math.hypot(position.x - 5, position.z)).toBeLessThan(LUNA_FOLLOW_DISTANCE + 0.6)
  })
})

describe('recoverySpot', () => {
  it('returns a free point near the owner, outside walls', () => {
    const walls = [wall(-3, 0, 3, 0)]
    const spot = recoverySpot({ x: 0, z: 0.5 }, walls)
    const distanceToWall = Math.abs(spot.z)
    expect(distanceToWall).toBeGreaterThanOrEqual(LUNA_RADIUS)
  })

  it('falls back to a resolved position when the whole ring is blocked', () => {
    const walls: WallCollider[] = []
    for (let i = -8; i <= 8; i++) walls.push(wall(i, -8, i, 8), wall(-8, i, 8, i))
    const spot = recoverySpot({ x: 0, z: 0 }, walls)
    expect(Number.isFinite(spot.x)).toBe(true)
    expect(Number.isFinite(spot.z)).toBe(true)
  })
})
