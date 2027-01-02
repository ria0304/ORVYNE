/**
 * Pure camera rig math (Pack 4, F4.1).
 *
 * Third-person follow pose (with wall-collision clamping), speed-based FOV,
 * first-person head pose and photo-mode orbit pose — all as plain numbers
 * so WorldCanvas only has to apply them. Angles follow the Lane convention:
 * forward = (-sin yaw, -cos yaw), camera sits behind at +yaw offset.
 */

export interface Vec3n { x: number; y: number; z: number }
export interface SegmentCollider { ax: number; az: number; bx: number; bz: number }

export interface FollowOptions {
  player: Vec3n & { yaw: number; pitch: number }
  driving: boolean
  sitting: boolean
  seatYaw: number
  colliders: SegmentCollider[]
}

export interface CameraPose {
  position: Vec3n
  look: Vec3n
}

const clamp = (value: number, min: number, max: number) =>
  Number.isFinite(value) ? Math.max(min, Math.min(max, value)) : min

/** Frame-rate independent damping factor: 1 - exp(-dt * rate). */
export function dampFactor(dt: number, rate: number): number {
  const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
  return 1 - Math.exp(-safeDt * Math.max(0, rate))
}

/** Nearest intersection t∈(0,1) of segment look→desired with colliders (XZ). */
export function segmentHitT(look: Vec3n, desired: Vec3n, colliders: SegmentCollider[]): number {
  const dx = desired.x - look.x
  const dz = desired.z - look.z
  let tHit = 1
  for (const c of colliders) {
    const ex = c.bx - c.ax
    const ez = c.bz - c.az
    const denom = dx * ez - dz * ex
    if (Math.abs(denom) < 1e-9) continue
    const wx = c.ax - look.x
    const wz = c.az - look.z
    const segT = (wx * ez - wz * ex) / denom
    const u = (wx * dz - wz * dx) / denom
    if (segT > 0.02 && segT < 1 && u >= 0 && u <= 1 && segT < tHit) tHit = segT
  }
  return tHit
}

/** Third-person follow pose (walking boom, driving chase boom, seated front-side). */
export function followPose(options: FollowOptions): CameraPose {
  const { player, driving, sitting, seatYaw, colliders } = options
  const distance = driving ? 7.6 : 4.35
  const height = driving ? 2.9 + player.pitch * 1.6 : 2.15 + player.pitch * 1.4
  const sin = Math.sin(player.yaw)
  const cos = Math.cos(player.yaw)
  const look: Vec3n = {
    x: player.x,
    y: player.y + (driving ? 0.95 : 1.25) + player.pitch * 2,
    z: player.z,
  }
  let position: Vec3n
  if (sitting) {
    const fwd = { x: -Math.sin(seatYaw), z: -Math.cos(seatYaw) }
    const right = { x: Math.cos(seatYaw), z: -Math.sin(seatYaw) }
    position = {
      x: look.x + fwd.x * 3.0 + right.x * 1.15,
      y: look.y + 0.55,
      z: look.z + fwd.z * 3.0 + right.z * 1.15,
    }
  } else {
    position = {
      x: player.x + sin * distance,
      y: Math.max(1.15, player.y + height),
      z: player.z + cos * distance,
    }
  }
  // Keep the camera out of walls: pull in along the look→camera segment.
  const tHit = segmentHitT(look, position, colliders)
  if (tHit < 1) {
    const t = Math.max(0.14, tHit * 0.85)
    position = {
      x: look.x + (position.x - look.x) * t,
      y: Math.max(1.15, look.y + (position.y - look.y) * t),
      z: look.z + (position.z - look.z) * t,
    }
  }
  return { position, look }
}

/** Vertical FOV (degrees) widening with speed: calm walk → sprint → driving. */
export function fovForSpeed(speedMps: number, driving: boolean, baseFov = 58): number {
  const speed = Number.isFinite(speedMps) ? Math.abs(speedMps) : 0
  const base = clamp(baseFov, 50, 75)
  if (driving) return clamp(base + speed * 1.1, base, base + 13)
  return clamp(base + Math.max(0, speed - 4) * 1.6, base, base + 7)
}

/** First-person eye pose with a subtle stride bob. */
export function firstPersonPose(player: Vec3n & { yaw: number; pitch: number }, bobPhase: number, moving: boolean): CameraPose {
  const bob = moving ? Math.sin(bobPhase * 2) * 0.035 : 0
  const sin = Math.sin(player.yaw)
  const cos = Math.cos(player.yaw)
  const position: Vec3n = {
    x: player.x - sin * 0.05,
    y: player.y + 1.58 + bob,
    z: player.z - cos * 0.05,
  }
  const look: Vec3n = {
    x: position.x - sin * 4,
    y: position.y - Math.tan(player.pitch) * 4,
    z: position.z - cos * 4,
  }
  return { position, look }
}

/** Photo-mode orbit pose around a focus point. */
export function photoPose(focus: Vec3n, yaw: number, pitch: number, distance: number): CameraPose {
  const dist = clamp(distance, 1.5, 14)
  const p = clamp(pitch, -1.2, 1.2)
  const horizontal = Math.cos(p) * dist
  return {
    position: {
      x: focus.x + Math.sin(yaw) * horizontal,
      y: focus.y + Math.sin(p) * dist,
      z: focus.z + Math.cos(yaw) * horizontal,
    },
    look: { ...focus },
  }
}
