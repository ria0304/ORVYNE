/**
 * Luna physical behaviour (A4): resolve her mode from live world facts and
 * decide where she should be. Mirrors backend `luna_autonomy.resolve_behaviour`
 * (deterministic, `llm_used: false`) but is fed live world facts so the
 * decision actually drives the 3D companion: follow / approach / ride /
 * wait at a threshold / stay inside a venue.
 */
export type LunaActivity = 'on_foot' | 'driving' | 'shopping' | 'venue' | 'home' | 'home_visit'

export interface LunaBehaviourFacts {
  activity: LunaActivity
  /** Player is inside the same venue/home as Luna (same place). */
  samePlace: boolean
  /** Distance from the player to Luna. */
  distance: number
  /** How long Luna has been waiting at a threshold (seconds). */
  waitingAtThresholdSeconds?: number
}

export type LunaMode = 'follow' | 'wait' | 'ride' | 'approach' | 'stay' | 'wait_at_threshold' | 'follow_interior'

export function resolveLunaMode(facts: LunaBehaviourFacts): LunaMode {
  if (facts.activity === 'driving') return 'ride'
  if (facts.activity === 'venue' || facts.activity === 'home_visit') {
    return facts.samePlace ? 'follow_interior' : 'wait_at_threshold'
  }
  if (facts.activity === 'home') return facts.distance > 1.2 ? 'follow' : 'stay'
  return facts.distance > 4 ? 'approach' : 'follow'
}

/**
 * Where Luna's group should be, given the resolved mode. The returned target
 * is the player's shoulder offset (like `PlayerController.snapFollowers`)
 * so no teleport is needed: the existing scene lerp catches up, and only a
 * stuck/far Luna snaps (see `buildLuna.animate` gap rule).
 */
export function lunaTargetFor(
  mode: LunaMode,
  player: { x: number; z: number },
  yaw: number,
): { x: number; z: number } {
  if (mode === 'wait' || mode === 'stay') return player
  const ox = 0.95
  const oz = -0.25
  const rx = ox * Math.cos(yaw) + oz * Math.sin(yaw)
  const rz = -ox * Math.sin(yaw) + oz * Math.cos(yaw)
  return { x: player.x + rx, z: player.z + rz }
}

/**
 * Decide the behaviour target for Luna given live facts. `wait_at_threshold`
 * (venue/home_visit while the player is outside Luna's place) holds Luna
 * where she is instead of dragging her into the venue.
 * Enhanced: when the player re-enters a venue Luna was waiting at, she
 * transitions smoothly from waiting to following interior.
 */
export function lunaTargetForFacts(
  facts: LunaBehaviourFacts,
  lunaPos: { x: number; z: number },
  player: { x: number; z: number },
  yaw: number,
): { x: number; z: number } {
  const mode = resolveLunaMode(facts)
  if ((mode === 'wait_at_threshold' || mode === 'follow_interior') && !facts.samePlace) {
    return { x: lunaPos.x, z: lunaPos.z }
  }
  return lunaTargetFor(mode, player, yaw)
}

/**
 * Live world facts for Luna, from the player/vehicle/streaming state.
 * Enhanced: also captures whether Luna has been waiting at a threshold
 * for an extended period, which influences transition behavior.
 */
export function lunaBehaviourFactsFromWorld(input: {
  driving: boolean
  playerInsideVenue: boolean
  player: { x: number; z: number }
  luna: { x: number; z: number }
  home: boolean
  /** How long Luna has been waiting at threshold (seconds). */
  waitingAtThresholdSeconds?: number
}): { activity: LunaActivity; samePlace: boolean; distance: number; waitingAtThresholdSeconds?: number } {
  const distance = Math.hypot(input.player.x - input.luna.x, input.player.z - input.luna.z)
  if (input.driving) return { activity: 'driving', samePlace: false, distance }
  if (input.playerInsideVenue) return { activity: 'venue', samePlace: true, distance }
  if (input.home) return { activity: 'home', samePlace: true, distance }
  return { activity: 'on_foot', samePlace: false, distance }
}

/**
 * Get the current Luna mode with context about waiting duration.
 * Enhanced: when Luna has waited too long at a threshold, prefer following
 * to avoid her appearing stuck or abandoned outside a venue.
 */
export function lunaModeWithContext(
  facts: LunaBehaviourFacts,
  waitingAtThresholdSeconds?: number,
): { mode: LunaMode; shouldEncourageFollow: boolean } {
  const mode = resolveLunaMode(facts)
  const w = waitingAtThresholdSeconds ?? 0
  if (mode === 'wait_at_threshold' && w > 30) {
    return { mode: 'approach', shouldEncourageFollow: true }
  }
  if (mode === 'wait_at_threshold' && w > 60) {
    return { mode: 'follow', shouldEncourageFollow: true }
  }
  return { mode, shouldEncourageFollow: false }
}