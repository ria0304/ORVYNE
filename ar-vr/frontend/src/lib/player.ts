import * as THREE from 'three'
import { resolveCollisions, type WallCollider } from './collision'

export interface InputState {
  forward: boolean
  backward: boolean
  left: boolean
  right: boolean
  jump: boolean
  sprint: boolean
  crouch: boolean
}

export interface PlayerOptions {
  canJump: boolean
  canSprint: boolean
  canCrouch: boolean
  speedMultiplier?: number
}

export interface PlayerState {
  /** Feet position. y === 0 is the floor. */
  position: THREE.Vector3
  velocityY: number
  onGround: boolean
  /** Radians around Y. 0 looks down -Z. */
  yaw: number
  /** Radians, clamped to ±(π/2 - ε). */
  pitch: number
  crouching: boolean
  sprinting: boolean
}

export const EYE_HEIGHT = 1.6
export const CROUCH_EYE_HEIGHT = 1.0
export const WALK_SPEED = 4
export const SPRINT_SPEED = 7
export const CROUCH_SPEED = 2
export const JUMP_SPEED = 5
export const GRAVITY = 9.8
export const WORLD_LIMIT = 45
const MAX_PITCH = Math.PI / 2 - 0.05

export const emptyInput = (): InputState => ({
  forward: false,
  backward: false,
  left: false,
  right: false,
  jump: false,
  sprint: false,
  crouch: false,
})

export const defaultOptions: PlayerOptions = { canJump: true, canSprint: true, canCrouch: true }

export function createPlayer(spawn = new THREE.Vector3(0, 0, 8)): PlayerState {
  return {
    position: spawn.clone(),
    velocityY: 0,
    onGround: true,
    yaw: 0,
    pitch: 0,
    crouching: false,
    sprinting: false,
  }
}

export const eyeHeight = (p: PlayerState) => (p.crouching ? CROUCH_EYE_HEIGHT : EYE_HEIGHT)

export function applyLook(p: PlayerState, dx: number, dy: number, sensitivity = 0.0022) {
  p.yaw -= dx * sensitivity
  p.pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, p.pitch - dy * sensitivity))
}

const UP = new THREE.Vector3(0, 1, 0)

/** Advance the player by `dt` seconds. Mutates and returns `p`. */
export function stepPlayer(
  p: PlayerState,
  input: InputState,
  dt: number,
  options: PlayerOptions = defaultOptions,
  colliders: readonly WallCollider[] = [],
  scratchMove: THREE.Vector3 = new THREE.Vector3(),
): PlayerState {
  dt = Math.min(Math.max(dt, 0), 0.1) // tolerate tab-switch spikes

  p.crouching = options.canCrouch && input.crouch
  p.sprinting = options.canSprint && input.sprint && !p.crouching
  const baseSpeed = p.sprinting ? SPRINT_SPEED : p.crouching ? CROUCH_SPEED : WALK_SPEED
  const speed = baseSpeed * (options.speedMultiplier ?? 1)

  scratchMove.set(
    (input.right ? 1 : 0) - (input.left ? 1 : 0),
    0,
    (input.backward ? 1 : 0) - (input.forward ? 1 : 0),
  )
  if (scratchMove.lengthSq() > 0) {
    scratchMove.normalize().applyAxisAngle(UP, p.yaw).multiplyScalar(speed * dt)
    p.position.add(scratchMove)
    resolveCollisions(p.position, colliders)
  }
  p.position.x = Math.max(-WORLD_LIMIT, Math.min(WORLD_LIMIT, p.position.x))
  p.position.z = Math.max(-WORLD_LIMIT, Math.min(WORLD_LIMIT, p.position.z))

  if (options.canJump && input.jump && p.onGround) {
    p.velocityY = JUMP_SPEED
    p.onGround = false
  }
  p.velocityY -= GRAVITY * dt
  p.position.y += p.velocityY * dt
  if (p.position.y <= 0) {
    p.position.y = 0
    p.velocityY = 0
    p.onGround = true
  }
  return p
}

export function dampVector(current: THREE.Vector3, target: THREE.Vector3, lambda: number, dt: number): THREE.Vector3 {
  const alpha = 1 - Math.exp(-lambda * Math.min(Math.max(dt, 0), 0.1))
  return current.lerp(target, alpha)
}

export interface CameraPose {
  position: THREE.Vector3
  target: THREE.Vector3
}

const POSE_EYE = new THREE.Vector3()
const POSE_FORWARD = new THREE.Vector3()
const POSE_EULER = new THREE.Euler(0, 0, 0, 'YXZ')

/** Camera position/target for the given perspective. */
export function cameraPose(p: PlayerState, perspective: 'first' | 'third', out?: CameraPose): CameraPose {
  const result = out ?? { position: new THREE.Vector3(), target: new THREE.Vector3() }
  POSE_EYE.copy(p.position)
  POSE_EYE.y += eyeHeight(p)
  POSE_EULER.set(p.pitch, p.yaw, 0, 'YXZ')
  POSE_FORWARD.set(0, 0, -1).applyEuler(POSE_EULER)
  if (perspective === 'first') {
    result.position.copy(POSE_EYE)
    result.target.copy(POSE_EYE).add(POSE_FORWARD)
    return result
  }
  result.position.copy(POSE_EYE).addScaledVector(POSE_FORWARD, -4)
  result.position.y = Math.max(result.position.y + 0.6, 0.3)
  result.target.copy(POSE_EYE)
  return result
}

export const XR_MOVE_SPEED = WALK_SPEED * 0.4
export const XR_SNAP_ANGLE = Math.PI / 6
const XR_AXIS_DEADZONE = 0.15
const XR_SNAP_THRESHOLD = 0.7
const XR_SNAP_RESET = 0.3

const xrAxis = (axes: readonly number[], primary: number, fallback: number) => {
  const value = axes[primary] ?? axes[fallback] ?? 0
  if (!Number.isFinite(value)) return 0
  return Math.max(-1, Math.min(1, value))
}

export function xrMoveDelta(axes: readonly number[], yaw: number, dt: number, out: THREE.Vector3 = new THREE.Vector3()): THREE.Vector3 {
  const x = xrAxis(axes, 2, 0)
  const y = xrAxis(axes, 3, 1)
  const magnitude = Math.hypot(x, y)
  if (magnitude <= XR_AXIS_DEADZONE) return out.set(0, 0, 0)
  const strength = Math.min(1, (magnitude - XR_AXIS_DEADZONE) / (1 - XR_AXIS_DEADZONE))
  const step = Math.min(Math.max(dt, 0), 0.1)
  return out.set((x / magnitude) * strength, 0, -(y / magnitude) * strength)
    .applyAxisAngle(UP, yaw)
    .multiplyScalar(XR_MOVE_SPEED * step)
}

export function snapTurnStep(x: number, ready: boolean): { delta: number; ready: boolean } {
  if (!ready) return { delta: 0, ready: Math.abs(x) < XR_SNAP_RESET }
  if (Math.abs(x) > XR_SNAP_THRESHOLD) return { delta: -Math.sign(x) * XR_SNAP_ANGLE, ready: false }
  return { delta: 0, ready: true }
}

const FEET_OFFSET = new THREE.Vector3()

export function xrFeetFromRig(
  rigPosition: THREE.Vector3,
  headLocalPosition: THREE.Vector3,
  rigYaw: number,
  out: THREE.Vector3 = new THREE.Vector3(),
): THREE.Vector3 {
  FEET_OFFSET.set(headLocalPosition.x, 0, headLocalPosition.z).applyAxisAngle(UP, rigYaw)
  const x = Math.max(-WORLD_LIMIT, Math.min(WORLD_LIMIT, rigPosition.x + FEET_OFFSET.x))
  const z = Math.max(-WORLD_LIMIT, Math.min(WORLD_LIMIT, rigPosition.z + FEET_OFFSET.z))
  return out.set(x, Math.max(0, headLocalPosition.y - EYE_HEIGHT), z)
}
