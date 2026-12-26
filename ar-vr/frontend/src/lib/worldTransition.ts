/**
 * ORVYNE world-continuity helpers.
 *
 * Entering or leaving a streamed destination swaps the cell (geometry,
 * colliders, bounds) while one renderer, one player, one camera, one vehicle
 * and one set of companions stay alive. These pure helpers snapshot that
 * shared state before the swap and check it again afterwards so a transition
 * can never silently reset the things the player owns.
 *
 * They are renderer-agnostic and deterministic, so the browser runtime and the
 * tests use exactly the same definition of "continuous".
 */

export type WorldCameraMode = 'follow' | 'first' | 'photo'

export interface WorldPose {
  x: number
  z: number
  yaw: number
  pitch: number
}

export interface WorldVehicle {
  driving: boolean
  x: number
  z: number
  yaw: number
}

export interface WorldCompanions {
  luna: { x: number; z: number }
  pet: { x: number; z: number }
}

export interface WorldSnapshot {
  /** The destination the player is in, or null on the streets. */
  destinationId: string | null
  player: WorldPose
  cameraMode: WorldCameraMode
  vehicle: WorldVehicle
  companions: WorldCompanions
  /** Raw Lane clock seconds (drives day/time/weather/season). */
  clockSeconds: number
  seatedAt: { x: number; z: number } | null
}

export interface SnapshotInput {
  destinationId: string | null
  player: WorldPose
  cameraMode: WorldCameraMode
  vehicle: WorldVehicle
  companions: WorldCompanions
  clockSeconds: number
  seatedAt?: { x: number; z: number } | null
}

export interface ContinuityCheck {
  /** Names of the pieces of state that survived the swap unchanged. */
  preserved: string[]
  /** Names of the pieces of state that were reset or moved unexpectedly. */
  lost: string[]
  /** True when nothing in the continuity contract was dropped. */
  continuous: boolean
}

export interface TransitionTiming {
  /** Fade to the occluding colour, in milliseconds. */
  fadeOutMs: number
  /** Time spent occluded while the cell streams in. */
  holdMs: number
  /** Fade back to the world, in milliseconds. */
  fadeInMs: number
}

export type TransitionStage = 'visible' | 'closing' | 'occluded' | 'opening'

const POSITION_EPSILON = 0.02
const CLOCK_EPSILON = 1.5
/** A follower may lag a little, but a reset to the world origin is far larger. */
const MAX_COMPANION_FOLLOW = 6

const near = (a: number, b: number, epsilon = POSITION_EPSILON): boolean => Math.abs(a - b) <= epsilon

function pose(input: WorldPose): WorldPose {
  return { x: input.x, z: input.z, yaw: input.yaw, pitch: input.pitch }
}

function point(input: { x: number; z: number }): { x: number; z: number } {
  return { x: input.x, z: input.z }
}

/** Take a defensive copy so the caller can mutate the live world freely. */
export function captureWorldSnapshot(input: SnapshotInput): WorldSnapshot {
  return {
    destinationId: input.destinationId,
    player: pose(input.player),
    cameraMode: input.cameraMode,
    vehicle: { ...input.vehicle },
    companions: {
      luna: point(input.companions.luna),
      pet: point(input.companions.pet),
    },
    clockSeconds: input.clockSeconds,
    seatedAt: input.seatedAt ? point(input.seatedAt) : null,
  }
}

/**
 * Companion positions in the player's local frame. `snapFollowers` rotates the
 * formation with the player's yaw, so a doorway turn must not read as the
 * companions drifting: compare the formation, not world axes.
 */
export function companionOffsets(snapshot: WorldSnapshot): {
  luna: { x: number; z: number }
  pet: { x: number; z: number }
} {
  const yaw = snapshot.player.yaw
  const cos = Math.cos(yaw)
  const sin = Math.sin(yaw)
  const local = (dx: number, dz: number) => ({
    x: dx * cos - dz * sin,
    z: dx * sin + dz * cos,
  })
  return {
    luna: local(
      snapshot.companions.luna.x - snapshot.player.x,
      snapshot.companions.luna.z - snapshot.player.z,
    ),
    pet: local(
      snapshot.companions.pet.x - snapshot.player.x,
      snapshot.companions.pet.z - snapshot.player.z,
    ),
  }
}

function sameSeat(a: WorldSnapshot['seatedAt'], b: WorldSnapshot['seatedAt']): boolean {
  if (!a && !b) return true
  if (!a || !b) return false
  return near(a.x, b.x) && near(a.z, b.z)
}

/**
 * Compare the world before and after a cell swap. The place itself and the
 * player's position/facing are *expected* to change (that is what entering a
 * building does); everything else — camera mode, look pitch, the parked
 * vehicle, companion formation, Lane clock and seat state — must survive.
 */
export function compareWorldSnapshots(before: WorldSnapshot, after: WorldSnapshot): ContinuityCheck {
  const preserved: string[] = []
  const lost: string[] = []
  const check = (name: string, ok: boolean) => {
    if (ok) preserved.push(name)
    else lost.push(name)
  }

  check('cameraMode', before.cameraMode === after.cameraMode)
  check('lookPitch', near(before.player.pitch, after.player.pitch))
  // The car itself keeps its world position/yaw even when the player steps out
  // to go inside. The `driving` flag may legitimately flip on entry.
  check(
    'vehicle',
    near(before.vehicle.x, after.vehicle.x)
      && near(before.vehicle.z, after.vehicle.z)
      && near(before.vehicle.yaw, after.vehicle.yaw),
  )
  // Companions are animated followers, so a doorway may legitimately re-form
  // them beside the player. What must never happen is a reset to their
  // build-time spots (effectively the world origin) or them being left behind.
  const afterOffsets = companionOffsets(after)
  const inFollowRange = (offset: { x: number; z: number }) =>
    Math.hypot(offset.x, offset.z) <= MAX_COMPANION_FOLLOW
  check('companions', inFollowRange(afterOffsets.luna) && inFollowRange(afterOffsets.pet))
  check('clock', near(before.clockSeconds, after.clockSeconds, CLOCK_EPSILON))
  check('seat', sameSeat(before.seatedAt, after.seatedAt))

  return { preserved, lost, continuous: lost.length === 0 }
}

/** Doorway fade timings; reduced-motion users cut instantly. */
export function transitionTiming(reducedMotion: boolean): TransitionTiming {
  if (reducedMotion) return { fadeOutMs: 0, holdMs: 0, fadeInMs: 0 }
  return { fadeOutMs: 140, holdMs: 50, fadeInMs: 220 }
}

export function totalTransitionMs(timing: TransitionTiming): number {
  return timing.fadeOutMs + timing.holdMs + timing.fadeInMs
}

/** Which half of the transition a monotonic elapsed time falls in. */
export function transitionStageAt(elapsedMs: number, timing: TransitionTiming): TransitionStage {
  if (elapsedMs <= 0) return 'visible'
  if (elapsedMs < timing.fadeOutMs) return 'closing'
  if (elapsedMs < timing.fadeOutMs + timing.holdMs) return 'occluded'
  if (elapsedMs < totalTransitionMs(timing)) return 'opening'
  return 'visible'
}

/**
 * Occluder opacity for a given stage: it reaches full black only for the short
 * hold, so the new cell never appears as a black-and-then-pop scene change.
 */
export function transitionOpacity(progress: number): number {
  const clamped = Math.max(0, Math.min(1, progress))
  if (clamped < 0.4) return clamped / 0.4
  if (clamped < 0.55) return 1
  return Math.max(0, 1 - (clamped - 0.55) / 0.45)
}
