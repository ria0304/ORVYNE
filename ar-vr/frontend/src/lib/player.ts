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
/** Keep each character collision query shorter than the diameter of the player collider. */
const PLAYER_MAX_STEP = 0.15
const MAX_PLAYER_SUBSTEPS = 64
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
