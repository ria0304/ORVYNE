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
  /** Half-extent of the walkable square. Defaults to WORLD_LIMIT; the city world raises it. */
  worldLimit?: number
  /**
   * Explicit walkable rectangle (Priority 1 world zones: the city district
   * and each streamed venue cell). Takes precedence over worldLimit.
   */
  bounds?: { minX: number; maxX: number; minZ: number; maxZ: number }
  /**
   * Walkable surface height at (x, z) for a mover whose feet are at `currentY`. Used for multi-floor buildings and
   * ramps. Omitted means a flat world at y = 0.
   */
  groundHeight?: (x: number, z: number, currentY: number) => number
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
export const VEHICLE_RADIUS = 1.1
export const VEHICLE_MAX_SPEED = 24
export const VEHICLE_BOOST_SPEED = 32
const RAMP_SNAP = 0.45
const MAX_PITCH = Math.PI / 2 - 0.05

export interface VehicleState { speed: number }

export function createVehicleState(): VehicleState { return { speed: 0 } }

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
  if (options.bounds) {
    const b = options.bounds
    p.position.x = Math.max(b.minX, Math.min(b.maxX, p.position.x))
    p.position.z = Math.max(b.minZ, Math.min(b.maxZ, p.position.z))
  } else {
    const limit = options.worldLimit ?? WORLD_LIMIT
    p.position.x = Math.max(-limit, Math.min(limit, p.position.x))
    p.position.z = Math.max(-limit, Math.min(limit, p.position.z))
  }

  if (options.canJump && input.jump && p.onGround) {
    p.velocityY = JUMP_SPEED
    p.onGround = false
  }
  const floorY = options.groundHeight ? options.groundHeight(p.position.x, p.position.z, p.position.y) : 0
  // Stay glued to a descending ramp instead of hopping off it frame by frame.
  if (p.onGround && p.velocityY <= 0 && p.position.y > floorY && p.position.y - floorY <= RAMP_SNAP) {
    p.position.y = floorY
  }
  p.velocityY -= GRAVITY * dt
  p.position.y += p.velocityY * dt
  if (p.position.y <= floorY) {
    p.position.y = floorY
    p.velocityY = 0
    p.onGround = true
  } else if (p.velocityY !== 0 || p.position.y > floorY + 1e-4) {
    p.onGround = false
  }
  return p
}

/** Longest distance one collision step may cover; faster vehicles are advanced in several sub-steps. */
const VEHICLE_MAX_STEP = 0.35

/**
 * Advance the player's car. Large frame times and high speeds are split into sub-steps so a fast car can never skip
 * through a wall or another vehicle between two collision checks.
 */
export function stepVehicle(
  player: PlayerState,
  vehicle: VehicleState,
  input: InputState,
  dt: number,
  colliders: readonly WallCollider[] = [],
  scratchPosition: THREE.Vector3 = new THREE.Vector3(),
  bounds?: { minX: number; maxX: number; minZ: number; maxZ: number },
): VehicleState {
  dt = Math.min(Math.max(dt, 0), 0.1)
  const reach = Math.abs(vehicle.speed) * dt
  const steps = Math.max(1, Math.min(8, Math.ceil(reach / VEHICLE_MAX_STEP)))
  const sub = dt / steps
  for (let i = 0; i < steps; i++) {
    stepVehicleOnce(player, vehicle, input, sub, colliders, scratchPosition, bounds)
    if (vehicle.speed === 0) break
  }
  return vehicle
}

/**
 * One integration step with a power curve (strong launch, tapering near top speed), engine braking, speed-sensitive
 * steering and a handbrake (crouch key) that sheds speed and tightens the turn for drifts.
 */
function stepVehicleOnce(
  player: PlayerState,
  vehicle: VehicleState,
  input: InputState,
  dt: number,
  colliders: readonly WallCollider[],
  scratchPosition: THREE.Vector3,
  bounds?: { minX: number; maxX: number; minZ: number; maxZ: number },
): VehicleState {
  const forward = input.forward && !input.backward
  const reverse = input.backward && !input.forward
  const top = input.sprint ? VEHICLE_BOOST_SPEED : VEHICLE_MAX_SPEED
  const handbrake = input.crouch && Math.abs(vehicle.speed) > 1
  if (forward) {
    if (vehicle.speed < 0) vehicle.speed = Math.min(0, vehicle.speed + 16 * dt)
    else {
      const headroom = Math.max(0, 1 - vehicle.speed / top)
      vehicle.speed = Math.min(top, vehicle.speed + (2.2 + 7.5 * headroom) * dt)
      if (vehicle.speed > top) vehicle.speed = Math.max(top, vehicle.speed - 6 * dt)
    }
  } else if (reverse) {
    vehicle.speed = vehicle.speed > 0
      ? Math.max(0, vehicle.speed - 18 * dt)
      : Math.max(-6, vehicle.speed - 4.5 * dt)
  } else {
    const drag = (1.4 + Math.abs(vehicle.speed) * 0.09) * dt
    vehicle.speed = Math.sign(vehicle.speed) * Math.max(0, Math.abs(vehicle.speed) - drag)
  }
  if (!forward && vehicle.speed > top) vehicle.speed = Math.max(top, vehicle.speed - 6 * dt)
  if (handbrake) vehicle.speed = Math.sign(vehicle.speed) * Math.max(0, Math.abs(vehicle.speed) - 20 * dt)

  const steering = Number(input.left) - Number(input.right)
  if (steering && Math.abs(vehicle.speed) > 0.15) {
    const abs = Math.abs(vehicle.speed)
    const launch = Math.min(1, abs / 2.5)
    // Full lock at low speed, progressively less at highway speed so the car stays stable.
    const lock = 0.95 / (1 + abs * 0.09)
    const turn = steering * lock * launch * (handbrake ? 1.9 : 1) * Math.sign(vehicle.speed) * dt
    player.yaw += turn
  }
  player.sprinting = input.sprint && forward
  player.crouching = false
  player.velocityY = 0
  player.onGround = true

  const desiredX = player.position.x - Math.sin(player.yaw) * vehicle.speed * dt
  const desiredZ = player.position.z - Math.cos(player.yaw) * vehicle.speed * dt
  scratchPosition.set(desiredX, 0, desiredZ)
  resolveCollisions(scratchPosition, colliders, VEHICLE_RADIUS)
  const collisionDisplacement = Math.hypot(scratchPosition.x - desiredX, scratchPosition.z - desiredZ)
  if (collisionDisplacement > 0.04) vehicle.speed = 0
  // Explicit bounds replace the default world limit (the city world is larger than WORLD_LIMIT).
  const minX = (bounds?.minX ?? -WORLD_LIMIT) + VEHICLE_RADIUS
  const maxX = (bounds?.maxX ?? WORLD_LIMIT) - VEHICLE_RADIUS
  const minZ = (bounds?.minZ ?? -WORLD_LIMIT) + VEHICLE_RADIUS
  const maxZ = (bounds?.maxZ ?? WORLD_LIMIT) - VEHICLE_RADIUS
  const boundedX = Math.max(minX, Math.min(maxX, scratchPosition.x))
  const boundedZ = Math.max(minZ, Math.min(maxZ, scratchPosition.z))
  if (boundedX !== scratchPosition.x || boundedZ !== scratchPosition.z) vehicle.speed = 0
  player.position.x = boundedX
  player.position.z = boundedZ
  player.position.y = 0
  return vehicle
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

/** Check if the player is near a vehicle and return interaction info. */
export function vehicleInRange(playerPos: THREE.Vector3, vehicles: readonly { position: [number, number, number]; vehicle_id: string }[], range = 8): { inRange: boolean; vehicleId: string; distance: number } | null {
  for (const v of vehicles) {
    const dx = v.position[0] - playerPos.x
    const dz = v.position[2] - playerPos.z
    const d = Math.hypot(dx, dz)
    if (d <= range) return { inRange: true, vehicleId: v.vehicle_id, distance: d }
  }
  return null
}

/** Prompt text for vehicle interaction. */
export function vehicleInteractionText(vehicleId: string, parked: boolean): string {
  if (parked) return 'Press E to enter vehicle'
  return 'Press E to exit vehicle'
}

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
