import * as THREE from 'three'

/**
 * VR comfort helpers.
 *
 * Locomotion style, snap turn, the teleport arc and the motion vignette are all
 * pure values here so they can be unit-tested without a headset. The renderer
 * only applies their output.
 */
export type LocomotionStyle = 'smooth' | 'teleport'

/** Comfort options a player can toggle from the VR HUD. */
export interface XrComfortSettings {
  locomotion: LocomotionStyle
  /** Snap turning (comfort default) instead of continuous stick turn. */
  snapTurn: boolean
  /** Darken the edges while moving to reduce vection. */
  motionVignette: boolean
}

export const DEFAULT_XR_COMFORT: XrComfortSettings = {
  locomotion: 'smooth',
  snapTurn: true,
  motionVignette: true,
}

/** Teleport is only sensible on a floor the player can stand on. */
export const TELEPORT_MAX_DISTANCE = 8
export const TELEPORT_MIN_DISTANCE = 0.4
const TELEPORT_GRAVITY = 9.8
const ARC_STEPS = 28
const ARC_SPEED = 6

/**
 * Parabolic landing points for a controller ray. The arc stops at the first
 * point below the floor, so the returned `landing` is where the player would
 * stand (or null when nothing is reachable).
 */
export function teleportArc(
  origin: THREE.Vector3,
  direction: THREE.Vector3,
  floorHeight = 0,
  out: { points: THREE.Vector3[]; landing: THREE.Vector3 | null } = { points: [], landing: null },
): { points: THREE.Vector3[]; landing: THREE.Vector3 | null } {
  out.points.length = 0
  out.landing = null
  const dir = direction.clone()
  if (dir.lengthSq() < 1e-8) return out
  dir.normalize()
  // A forward/up-leaning throw: keep the horizontal heading but always arc up.
  const velocity = new THREE.Vector3(dir.x, Math.max(dir.y, -0.2) + 0.55, dir.z).normalize().multiplyScalar(ARC_SPEED)
  const point = origin.clone()
  let previous = point.clone()
  out.points.push(previous.clone())
  const step = 1 / ARC_STEPS
  for (let i = 1; i <= ARC_STEPS; i += 1) {
    const t = i * step
    point.copy(origin).addScaledVector(velocity, t)
    point.y -= 0.5 * TELEPORT_GRAVITY * t * t
    out.points.push(point.clone())
    if (point.y <= floorHeight) {
      // Interpolate the crossing so the marker sits exactly on the floor.
      const span = previous.y - point.y
      const k = span > 1e-6 ? (previous.y - floorHeight) / span : 1
      const landing = previous.clone().lerp(point, Math.max(0, Math.min(1, k)))
      landing.y = floorHeight
      const distance = Math.hypot(landing.x - origin.x, landing.z - origin.z)
      if (distance >= TELEPORT_MIN_DISTANCE && distance <= TELEPORT_MAX_DISTANCE) out.landing = landing
      break
    }
    previous = point.clone()
  }
  return out
}

export interface RecentreInput {
  /** Rig position and yaw (the world handle the player owns). */
  rigPosition: THREE.Vector3
  rigYaw: number
  /** Head position and yaw in the tracking space. */
  headPosition: THREE.Vector3
  headYaw: number
}

/**
 * Put the player's physical head over the logical player position. The headset
 * may be offset from the play-area origin; recentring removes that offset so
 * the avatar and the body agree again.
 */
export function recentreRig(input: RecentreInput, out: { position: THREE.Vector3; yaw: number } = { position: new THREE.Vector3(), yaw: 0 }): { position: THREE.Vector3; yaw: number } {
  const offset = new THREE.Vector3(input.headPosition.x, 0, input.headPosition.z).applyAxisAngle(new THREE.Vector3(0, 1, 0), input.rigYaw)
  out.position.copy(input.rigPosition).sub(offset)
  out.yaw = input.rigYaw - input.headYaw
  return out
}

/** Vignette strength (0..1) from the current locomotion speed, smoothed by the caller. */
export function vignetteStrength(speed: number, enabled: boolean, maxSpeed = 2): number {
  if (!enabled) return 0
  const ratio = Math.max(0, Math.min(1, Math.abs(speed) / Math.max(maxSpeed, 1e-3)))
  return ratio * 0.55
}

/** Per-eye render scale: foveated rendering keeps the centre sharp while the edges cost less. */
export function xrFramebufferScale(quality: 'high' | 'balanced' | 'low' | undefined): number {
  if (quality === 'low') return 0.7
  if (quality === 'balanced') return 0.85
  return 1
}

export function xrFoveation(quality: 'high' | 'balanced' | 'low' | undefined): number {
  if (quality === 'low') return 1
  if (quality === 'balanced') return 0.8
  return 0.65
}
