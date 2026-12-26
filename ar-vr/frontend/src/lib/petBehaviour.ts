import type { WallCollider } from './collision'
import { stepLunaFollow } from './lunaFollow'
import type { PetMood } from './pets'

/**
 * Local behaviour for a pet in the 3D home. Pure and AI-independent so it can
 * be unit-tested headlessly. Movement reuses the same collider-aware steering
 * as Luna, with a smaller radius, lower speed and a wander target around the
 * home.
 */

export type PetBehaviourMode = 'wander' | 'follow' | 'rest' | 'idle'

export interface PetBehaviourState {
  x: number
  z: number
  targetX: number
  targetZ: number
  /** Monotonic decision counter; also seeds deterministic wander targets. */
  decision: number
  nextDecisionAt: number
  stuckSeconds: number
  mode: PetBehaviourMode
}

export interface PetBehaviourInput {
  owner: { x: number; z: number }
  anchor: { x: number; z: number }
  colliders: readonly WallCollider[]
  dt: number
  time: number
  mood: PetMood
  /** Somewhere cosy to sleep (bed, armchair, pet bed), when one exists nearby. */
  restingSpot?: { x: number; z: number } | null
}

export interface PetBehaviourResult {
  state: PetBehaviourState
  moved: number
  mode: PetBehaviourMode
}

export const PET_RADIUS = 0.14
export const PET_MAX_SPEED = 1.9
export const PET_WANDER_RADIUS = 4
export const PET_FOLLOW_DISTANCE = 8
export const PET_REST_DISTANCE = 9

export function createPetBehaviour(x = 0, z = 0): PetBehaviourState {
  return { x, z, targetX: x, targetZ: z, decision: 0, nextDecisionAt: 0, stuckSeconds: 0, mode: 'idle' }
}

function hashString(value: string): number {
  let hash = 2166136261
  for (let i = 0; i < value.length; i++) hash = Math.imul(hash ^ value.charCodeAt(i), 16777619)
  return hash >>> 0
}

function mulberry32(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let t = Math.imul(state ^ (state >>> 15), 1 | state)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Deterministic wander target inside `radius` of the home anchor. */
export function petWanderTarget(
  petId: string,
  decision: number,
  anchor: { x: number; z: number },
  radius = PET_WANDER_RADIUS,
): { x: number; z: number } {
  const random = mulberry32(hashString(`${petId}:${decision}`))
  const angle = random() * Math.PI * 2
  const distance = 0.7 + random() * Math.max(0.1, radius - 0.7)
  return { x: anchor.x + Math.cos(angle) * distance, z: anchor.z + Math.sin(angle) * distance }
}

export function stepPetBehaviour(
  petId: string,
  state: PetBehaviourState,
  input: PetBehaviourInput,
): PetBehaviourResult {
  const dt = Math.min(Math.max(Number.isFinite(input.dt) ? input.dt : 0, 0), 0.1)
  const ownerDistance = Math.hypot(input.owner.x - state.x, input.owner.z - state.z)
  const next: PetBehaviourState = { ...state }

  const shouldRest = input.mood === 'sleepy' && !!input.restingSpot
    && Math.hypot(input.restingSpot!.x - input.anchor.x, input.restingSpot!.z - input.anchor.z) <= PET_REST_DISTANCE
  const shouldFollow = !shouldRest && ownerDistance > PET_FOLLOW_DISTANCE

  if (shouldRest) {
    next.mode = Math.hypot(input.restingSpot!.x - state.x, input.restingSpot!.z - state.z) < 0.6 ? 'idle' : 'rest'
    next.targetX = input.restingSpot!.x
    next.targetZ = input.restingSpot!.z
  } else if (shouldFollow) {
    next.mode = 'follow'
    next.targetX = input.owner.x
    next.targetZ = input.owner.z
  } else {
    next.mode = 'wander'
    const reached = Math.hypot(next.targetX - state.x, next.targetZ - state.z) < 0.4
    if (reached || input.time >= state.nextDecisionAt || state.mode === 'idle') {
      const target = petWanderTarget(petId, state.decision, input.anchor)
      next.targetX = target.x
      next.targetZ = target.z
      next.decision = state.decision + 1
      next.nextDecisionAt = input.time + 4 + (next.decision % 4)
    }
  }

  if (next.mode === 'idle') {
    next.stuckSeconds = 0
    return { state: next, moved: 0, mode: next.mode }
  }

  const result = stepLunaFollow({
    position: { x: state.x, z: state.z },
    target: { x: next.targetX, z: next.targetZ },
    colliders: input.colliders,
    dt,
    stuckSeconds: state.stuckSeconds,
    radius: PET_RADIUS,
    maxSpeed: PET_MAX_SPEED,
    stopDistance: 0.45,
  })
  next.x = result.position.x
  next.z = result.position.z
  next.stuckSeconds = result.stuckSeconds
  if (result.arrived) next.targetX = next.x
  return { state: next, moved: result.moved, mode: next.mode }
}
