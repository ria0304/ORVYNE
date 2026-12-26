import { describe, expect, it } from 'vitest'
import {
  advanceWaypointIndex,
  cruiserAutopilotInput,
  currentWaypoint,
  normaliseAngle,
  yawToward,
} from './cruiserAutopilot'

describe('yawToward', () => {
  it('matches the player heading convention (yaw 0 looks down -Z)', () => {
    expect(yawToward({ x: 0, z: 0 }, { x: 0, z: -10 })).toBeCloseTo(0, 6)
    expect(yawToward({ x: 0, z: 0 }, { x: 10, z: 0 })).toBeCloseTo(-Math.PI / 2, 6)
    expect(yawToward({ x: 0, z: 0 }, { x: -10, z: 0 })).toBeCloseTo(Math.PI / 2, 6)
  })

  it('wraps angles into (-π, π]', () => {
    expect(normaliseAngle(Math.PI * 3)).toBeCloseTo(Math.PI, 6)
    expect(normaliseAngle(-Math.PI * 3)).toBeCloseTo(Math.PI, 6)
    expect(normaliseAngle(Math.PI / 2)).toBeCloseTo(Math.PI / 2, 6)
  })
})

describe('cruiserAutopilotInput', () => {
  it('drives straight at a target ahead without steering', () => {
    const input = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 0, z: -40 }, 10)
    expect(input.forward).toBe(true)
    expect(input.left).toBe(false)
    expect(input.right).toBe(false)
    expect(input.backward).toBe(false)
  })

  it('steers left or right toward a target on each side', () => {
    const left = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: -40, z: -5 }, 8)
    const right = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 40, z: -5 }, 8)
    expect(left.left).toBe(true)
    expect(left.right).toBe(false)
    expect(right.right).toBe(true)
    expect(right.left).toBe(false)
  })

  it('brakes into a sharp turn at speed but keeps throttle at a crawl', () => {
    const fast = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 0, z: 30 }, 20)
    expect(fast.backward).toBe(true)
    expect(fast.forward).toBe(false)
    const slow = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 0, z: 30 }, 2)
    expect(slow.forward).toBe(true)
    expect(slow.backward).toBe(false)
  })

  it('coasts when the target is within the arrival radius', () => {
    const input = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 2, z: 2 }, 5)
    expect(input).toEqual({
      forward: false, backward: false, left: false, right: false, jump: false, sprint: false, crouch: false,
    })
  })

  it('honours a custom arrive radius and boost option', () => {
    const near = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 0, z: -10 }, 4, { arriveRadius: 12 })
    expect(near.forward).toBe(false)
    const boost = cruiserAutopilotInput({ x: 0, z: 0 }, 0, { x: 0, z: -40 }, 4, { boost: true })
    expect(boost.sprint).toBe(true)
  })
})

describe('route cursor', () => {
  const route = [{ x: 0, z: -10 }, { x: 0, z: -30 }, { x: 0, z: -60 }]

  it('advances past reached waypoints and stops at the last', () => {
    expect(advanceWaypointIndex({ x: 0, z: -4 }, route, 0, 6)).toBe(1)
    expect(advanceWaypointIndex({ x: 0, z: -29 }, route, 1, 6)).toBe(2)
    expect(advanceWaypointIndex({ x: 0, z: -60 }, route, 2, 6)).toBe(2)
  })

  it('returns the current target and handles empty routes', () => {
    expect(currentWaypoint(route, 1)).toEqual({ x: 0, z: -30 })
    expect(currentWaypoint(route, 99)).toEqual({ x: 0, z: -60 })
    expect(currentWaypoint([], 0)).toBeNull()
  })
})
