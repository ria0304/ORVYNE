/**
 * Luna physical autonomy client helpers (Agent 2 / A4).
 *
 * Pure decisions mirroring backend ``luna_autonomy``: follow / wait / ride /
 * approach through doors, portals and while driving, plus stuck recovery.
 * The scene lerp (buildLuna) executes the decision; portal/threshold
 * transitions call ``snapFollowers`` which is the hard recovery path.
 */
export type LunaMode = 'follow' | 'wait' | 'ride' | 'approach' | 'wait_at_threshold' | 'stay'

export interface LunaContextView {
  activity: 'on_foot' | 'driving' | 'shopping' | 'venue' | 'home' | 'home_visit'
  distance: number
  samePlace: boolean
}

export function resolveLunaMode(ctx: LunaContextView): LunaMode {
  if (ctx.activity === 'driving') return 'ride'
  // Phase 2: follow through doors instead of waiting outside. Luna keeps
  // approaching the owner's threshold and regroups once inside (the scene
  // lerp + snapFollowers handle the doorway crossing).
  if ((ctx.activity === 'venue' || ctx.activity === 'home_visit' || ctx.activity === 'shopping') && !ctx.samePlace) {
    return 'approach'
  }
  if (ctx.activity === 'home') return ctx.distance > 1.2 ? 'follow' : 'stay'
  return ctx.distance > 4 ? 'approach' : 'follow'
}

export interface LunaSample { x: number; z: number; t: number }

/** Stuck when Luna barely moved for >4s while the player kept moving. */
export function detectLunaStuck(samples: readonly LunaSample[], playerMovedM: number): boolean {
  if (samples.length < 2 || playerMovedM < 1.5) return false
  const span = samples[samples.length - 1].t - samples[0].t
  if (span < 4) return false
  const xs = samples.map(s => s.x)
  const zs = samples.map(s => s.z)
  return Math.max(...xs) - Math.min(...xs) < 0.05 && Math.max(...zs) - Math.min(...zs) < 0.05
}

/** Shoulder snap target beside the player (portal recovery). */
export function lunaSnapTarget(player: { x: number; z: number }, yaw: number): { x: number; z: number; y: number } {
  const ox = 0.95
  const oz = -0.25
  const rx = ox * Math.cos(yaw) + oz * Math.sin(yaw)
  const rz = -ox * Math.sin(yaw) + oz * Math.cos(yaw)
  return { x: player.x + rx, z: player.z + rz, y: 1.45 }
}

/** Proactive-speech gate: mute/quiet always wins; cooldown prevents spam. */
export function proactiveAllowed(opts: {
  enabled: boolean
  quietMode: boolean
  lastSentEpoch: number
  nowEpoch: number
  cooldownSeconds?: number
}): boolean {
  if (!opts.enabled || opts.quietMode) return false
  return opts.nowEpoch - opts.lastSentEpoch >= (opts.cooldownSeconds ?? 600)
}
