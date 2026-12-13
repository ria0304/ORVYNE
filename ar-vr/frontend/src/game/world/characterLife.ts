/**
 * Pure character-life helpers for Pack 2 (F2.2).
 *
 * Look-at angles and preview scale clamps — no Three.js, no allocations in
 * spirit (callers copy the two numbers). Angles use the Lane convention:
 * a figure facing heading `theta` looks along (sin theta, cos theta) in XZ
 * (because the parametric face sits at local +Z and mesh rotation.y = theta,
 * exactly as laneNpcs/WorldCanvas already orient figures).
 */

/** Head yaw/turn limits (radians). Heads turn, they don't spin. */
export const MAX_LOOK_YAW = 0.61 // ~35°
export const MAX_LOOK_PITCH = 0.35 // ~20°

export interface LookAngles {
  /** Relative yaw to turn the head by, clamped to ±MAX_LOOK_YAW. */
  yaw: number
  /** Pitch up (+) / down (−) to the target, clamped to ±MAX_LOOK_PITCH. */
  pitch: number
}

const clamp = (value: number, min: number, max: number, fallback = 0): number =>
  Number.isFinite(value) ? Math.max(min, Math.min(max, value)) : fallback

/** Wrap an angle to [-PI, PI]. */
export function wrapAngle(angle: number): number {
  if (!Number.isFinite(angle)) return 0
  let wrapped = angle % (Math.PI * 2)
  if (wrapped > Math.PI) wrapped -= Math.PI * 2
  if (wrapped < -Math.PI) wrapped += Math.PI * 2
  return wrapped
}

/**
 * Head angles for a figure at (fromX, fromZ) facing heading `facingTheta`
 * (atan2 convention: heading = atan2(dx, dz)) looking at a target point.
 * Eye height defaults to 1.5 m for both ends (standing figures).
 */
export function lookAngles(
  facingTheta: number,
  fromX: number, fromZ: number, fromY = 1.5,
  toX: number, toZ: number, toY = 1.5,
): LookAngles {
  const dx = toX - fromX
  const dz = toZ - fromZ
  const distXZ = Math.hypot(dx, dz)
  if (distXZ < 0.01 || !Number.isFinite(distXZ)) return { yaw: 0, pitch: 0 }
  const yaw = clamp(wrapAngle(Math.atan2(dx, dz) - facingTheta), -MAX_LOOK_YAW, MAX_LOOK_YAW)
  const pitch = clamp(Math.atan2(toY - fromY, distXZ), -MAX_LOOK_PITCH, MAX_LOOK_PITCH)
  return { yaw, pitch }
}

/** Clamps for the avatar-creator preview sliders (device-local, Pack 2). */
export function clampPreviewScale(heightScale: unknown, buildScale: unknown): { height: number; build: number } {
  const num = (value: unknown) =>
    value === null || value === undefined || value === '' ? Number.NaN : Number(value)
  return {
    height: clamp(num(heightScale), 0.9, 1.1, 1),
    build: clamp(num(buildScale), 0.85, 1.25, 1),
  }
}
