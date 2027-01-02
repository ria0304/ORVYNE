import { emptyInput, type InputState } from './player'

/**
 * Cruiser autopilot over the city street graph.
 *
 * The world already plans a street route (`planCityPath` / `nextCityWaypoint`).
 * This turns the next waypoint into the same `InputState` the manual controls
 * produce, so the existing vehicle physics and collision code drive the car
 * without a second movement implementation.
 *
 * Pure and deterministic, so the steering rules are unit-tested without a
 * renderer.
 */

export interface CruiseTarget {
  x: number
  z: number
}

/** Yaw that faces a target. Player heading is (-sin yaw, -cos yaw), so yaw 0 looks down -Z. */
export function yawToward(from: CruiseTarget, to: CruiseTarget): number {
  return Math.atan2(-(to.x - from.x), -(to.z - from.z))
}

/** Wrap an angle into (-π, π]. */
export function normaliseAngle(angle: number): number {
  let value = angle
  while (value > Math.PI) value -= Math.PI * 2
  while (value <= -Math.PI) value += Math.PI * 2
  return value
}

export interface AutopilotOptions {
  /** Heading error (radians) below which the wheel stays straight. */
  steerDeadzone?: number
  /** Distance (m) within which the current target counts as reached. */
  arriveRadius?: number
  /** Heading error (radians) above which the car brakes into the turn. */
  slowTurn?: number
  /** Speed (m/s) above which braking is allowed in a sharp turn. */
  brakeSpeed?: number
  /** Use the boost top speed on straights. */
  boost?: boolean
}

export const DEFAULT_AUTOPILOT: Required<AutopilotOptions> = {
  steerDeadzone: 0.04,
  arriveRadius: 6,
  slowTurn: 0.6,
  brakeSpeed: 6,
  boost: false,
}

/**
 * Steering/throttle input for one frame. Returns an idle input when the target
 * is within `arriveRadius`, letting the existing drag bring the car to rest.
 */
export function cruiserAutopilotInput(
  position: CruiseTarget,
  yaw: number,
  target: CruiseTarget,
  speed: number,
  options: AutopilotOptions = {},
): InputState {
  const config = { ...DEFAULT_AUTOPILOT, ...options }
  const input = emptyInput()
  const distance = Math.hypot(target.x - position.x, target.z - position.z)
  if (distance <= config.arriveRadius) return input
  const error = normaliseAngle(yawToward(position, target) - yaw)
  if (error > config.steerDeadzone) input.left = true
  else if (error < -config.steerDeadzone) input.right = true
  const absError = Math.abs(error)
  const absSpeed = Math.abs(speed)
  if (absError > config.slowTurn && absSpeed > config.brakeSpeed) {
    input.backward = true
  } else {
    input.forward = true
    input.sprint = config.boost && absError < config.steerDeadzone * 2
  }
  return input
}

/**
 * Advance a route cursor past every waypoint the car has already reached.
 * Keeps lookahead stable when several close nodes are passed in one frame.
 */
export function advanceWaypointIndex(
  position: CruiseTarget,
  route: readonly CruiseTarget[],
  index: number,
  arriveRadius = 6,
): number {
  let next = Math.max(0, Math.min(index, route.length - 1))
  while (next < route.length - 1 && Math.hypot(route[next].x - position.x, route[next].z - position.z) <= arriveRadius) {
    next += 1
  }
  return next
}

/** Current target for a route cursor, or null when the route is empty. */
export function currentWaypoint(
  route: readonly CruiseTarget[],
  index: number,
): CruiseTarget | null {
  if (!route.length) return null
  return route[Math.max(0, Math.min(index, route.length - 1))]
}
