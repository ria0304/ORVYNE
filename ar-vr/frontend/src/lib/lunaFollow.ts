import * as THREE from 'three'
import { resolveCollisions, type WallCollider } from './collision'
import { isPlanSegmentClear, planGridPath } from './navGrid'

/**
 * Steering for Luna, the personal robot companion.
 *
 * This module is deliberately pure and framework-free so the behaviour can be
 * unit-tested without WebGL. It is also independent of the AI provider: the
 * robot keeps following, summoning and recovering even when Luna's chat
 * service is unavailable.
 */

export const LUNA_RADIUS = 0.18
/** Comfortable stop distance while accompanying the owner. */
export const LUNA_FOLLOW_DISTANCE = 1.15
/** Closer stop distance when explicitly summoned. */
export const LUNA_SUMMON_DISTANCE = 0.7
export const LUNA_FOLLOW_SPEED = 7
/** Beyond this distance Luna is considered lost and is recovered near her owner. */
export const LUNA_RECOVERY_DISTANCE = 14
export const LUNA_STUCK_SECONDS = 2.2
export const LUNA_SUMMON_STUCK_SECONDS = 1.4

export interface LunaPlanarPoint {
  x: number
  z: number
}

export interface LunaFollowInput {
  position: LunaPlanarPoint
  target: LunaPlanarPoint
  colliders: readonly WallCollider[]
  dt: number
  /** Owner's feet height, used for multi-storey collider gates. */
  y?: number
  stuckSeconds?: number
  /** The owner called Luna: aim closer and recover sooner. */
  summoned?: boolean
  radius?: number
  /** Top speed for this mover (pets move slower than Luna). */
  maxSpeed?: number
  /** Override the comfortable stop distance (pets settle closer than Luna). */
  stopDistance?: number
  /**
   * Optional navigation waypoints (excluding the current position, ending at
   * the owner). When present Luna follows them instead of steering straight,
   * which carries her around walls that local sliding alone cannot pass.
   */
  path?: readonly LunaPlanarPoint[]
}

export interface LunaFollowResult {
  position: LunaPlanarPoint
  /** Distance actually travelled this step. */
  moved: number
  distance: number
  stuckSeconds: number
  /** True when Luna was repositioned because she was lost or blocked. */
  recovered: boolean
  arrived: boolean
  /** How many leading waypoints were consumed this step (path following only). */
  pathConsumed: number
}

/** A waypoint counts as reached within this radius while path-following. */
export const LUNA_WAYPOINT_ARRIVE = 0.35

const scratch = new THREE.Vector3()

const clampDt = (dt: number) => Math.min(Math.max(Number.isFinite(dt) ? dt : 0, 0), 0.1)

function isFree(x: number, z: number, y: number, colliders: readonly WallCollider[], radius: number): boolean {
  if (!colliders.length) return true
  scratch.set(x, y, z)
  resolveCollisions(scratch, colliders, radius)
  return Math.hypot(scratch.x - x, scratch.z - z) < 0.02
}

/**
 * Find the nearest free spot around `target` for Luna to reappear when lost or
 * blocked. Candidates start beside the owner (the usual companion offset) and
 * widen outward. Never returns a point inside a wall: the final fallback is the
 * owner's own position after collision resolution.
 */
export function recoverySpot(
  target: LunaPlanarPoint,
  colliders: readonly WallCollider[],
  radius = LUNA_RADIUS,
  y = 0,
): LunaPlanarPoint {
  const ring = [
    [0.9, 0.9], [-0.9, 0.9], [0.9, -0.9], [-0.9, -0.9],
    [1.3, 0], [-1.3, 0], [0, 1.3], [0, -1.3],
    [1.8, 1.8], [-1.8, 1.8], [1.8, -1.8], [-1.8, -1.8],
  ]
  for (const [ox, oz] of ring) {
    const x = target.x + ox
    const z = target.z + oz
    if (isFree(x, z, y, colliders, radius)) return { x, z }
  }
  scratch.set(target.x, y, target.z)
  resolveCollisions(scratch, colliders, radius)
  return { x: scratch.x, z: scratch.z }
}

/**
 * Advance Luna one frame toward `target`.
 *
 * Steering tries the straight line first, then progressively wider angles
 * around it, and keeps the candidate that gets closest to the target. This
 * slides her along walls and around furniture instead of pushing into them.
 * If every candidate fails she accumulates stuck time and is recovered nearby
 * after a short grace period, so she never remains permanently trapped.
 */
export function stepLunaFollow(input: LunaFollowInput): LunaFollowResult {
  const dt = clampDt(input.dt)
  const radius = input.radius ?? LUNA_RADIUS
  const y = input.y ?? 0
  const target = input.target
  const position = input.position
  const colliders = input.colliders
  const stuckSeconds = Math.max(0, input.stuckSeconds ?? 0)

  const dx = target.x - position.x
  const dz = target.z - position.z
  const distance = Math.hypot(dx, dz)
  const stopDistance = input.stopDistance ?? (input.summoned ? LUNA_SUMMON_DISTANCE : LUNA_FOLLOW_DISTANCE)
  const stuckLimit = input.summoned ? LUNA_SUMMON_STUCK_SECONDS : LUNA_STUCK_SECONDS

  // Follow a planned route when one is supplied, skipping waypoints already
  // reached this frame (a fast stride can clear more than one).
  const path = input.path
  let pathIndex = 0
  if (path) {
    while (pathIndex < path.length
      && Math.hypot(path[pathIndex].x - position.x, path[pathIndex].z - position.z) <= LUNA_WAYPOINT_ARRIVE) {
      pathIndex++
    }
  }
  const havePath = path !== undefined && pathIndex < path.length
  const steerTarget = havePath ? path![pathIndex] : target
  const steerDx = steerTarget.x - position.x
  const steerDz = steerTarget.z - position.z
  const steerDistance = Math.hypot(steerDx, steerDz)
  const pathConsumed = havePath || path ? Math.min(pathIndex, path?.length ?? 0) : 0

  // A live route keeps Luna walking toward a distant owner instead of
  // teleport-recovering on her; only a lost/no-route state recovers on range.
  const lost = distance > LUNA_RECOVERY_DISTANCE && !havePath
  if (lost || stuckSeconds > stuckLimit) {
    const spot = recoverySpot(target, colliders, radius, y)
    return {
      position: spot,
      moved: Math.hypot(spot.x - position.x, spot.z - position.z),
      distance: Math.hypot(target.x - spot.x, target.z - spot.z),
      stuckSeconds: 0,
      recovered: true,
      arrived: false,
      pathConsumed: path?.length ?? 0,
    }
  }

  if ((!havePath && distance <= stopDistance) || dt === 0 || (havePath && steerDistance < 1e-6)) {
    return {
      position: { x: position.x, z: position.z },
      moved: 0,
      distance,
      stuckSeconds: 0,
      recovered: false,
      arrived: distance <= stopDistance,
      pathConsumed,
    }
  }

  const speed = Math.min(input.maxSpeed ?? LUNA_FOLLOW_SPEED, Math.max(1.2, steerDistance * 2.4))
  const stride = speed * dt
  const baseAngle = Math.atan2(steerDx, steerDz)
  const angleOffsets = [0, 0.45, -0.45, 0.9, -0.9, 1.35, -1.35, Math.PI]
  let best: { x: number; z: number; distance: number } | null = null
  for (const offset of angleOffsets) {
    const angle = baseAngle + offset
    scratch.set(position.x + Math.sin(angle) * stride, y, position.z + Math.cos(angle) * stride)
    resolveCollisions(scratch, colliders, radius)
    const candidateDistance = Math.hypot(steerTarget.x - scratch.x, steerTarget.z - scratch.z)
    if (candidateDistance >= steerDistance - 1e-3) continue
    // Prefer real progress; the tiny angle penalty keeps the straight path when equal.
    const score = candidateDistance + Math.abs(offset) * 0.02
    if (!best || score < best.distance) best = { x: scratch.x, z: scratch.z, distance: candidateDistance }
  }

  if (!best) {
    return {
      position: { x: position.x, z: position.z },
      moved: 0,
      distance,
      stuckSeconds: stuckSeconds + dt,
      recovered: false,
      arrived: false,
      pathConsumed,
    }
  }

  return {
    position: { x: best.x, z: best.z },
    moved: Math.hypot(best.x - position.x, best.z - position.z),
    distance: Math.hypot(target.x - best.x, target.z - best.z),
    stuckSeconds: 0,
    recovered: false,
    arrived: Math.hypot(target.x - best.x, target.z - best.z) <= stopDistance,
    pathConsumed,
  }
}

/**
 * Plan a route for Luna when the straight line to her goal is blocked, or
 * return null when she can already walk straight there. The returned list ends
 * at `target` and excludes the current position, matching `stepLunaFollow`'s
 * `path` input.
 */
export function planLunaPath(
  position: LunaPlanarPoint,
  target: LunaPlanarPoint,
  colliders: readonly WallCollider[],
  radius = LUNA_RADIUS,
): LunaPlanarPoint[] | null {
  if (!colliders.length) return null
  if (isPlanSegmentClear(position, target, colliders, radius + 0.05)) return null
  return planGridPath(position, target, colliders, {
    cell: 1,
    pad: 5,
    clearance: radius + 0.12,
    maxCells: 120 * 120,
  })
}

/**
 * Companion follow target: the owner's position with a small side/behind bias
 * so Luna settles beside them rather than directly in front of the camera.
 * The stop distance is measured to this point, so the bias is intentionally
 * small compared with `LUNA_FOLLOW_DISTANCE`.
 */
export function followTarget(
  player: { x: number; z: number; yaw: number },
  out: LunaPlanarPoint = { x: 0, z: 0 },
): LunaPlanarPoint {
  const cos = Math.cos(player.yaw)
  const sin = Math.sin(player.yaw)
  out.x = player.x + cos * 0.35 + sin * 0.25
  out.z = player.z - sin * 0.35 + cos * 0.25
  return out
}
