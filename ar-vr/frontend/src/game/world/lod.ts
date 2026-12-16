/**
 * Distance-based level of detail for the Lane (Pack 12, unified world).
 *
 * One place decides how much per-frame work an actor deserves from how far
 * away it is and how powerful the device is: full (animate + details),
 * reduced (animate only) or culled (skip animation entirely). Pure and
 * deterministic so the streaming budgets stay testable.
 */

import type { EffectiveTier } from './quality'

export type LodLevel = 'full' | 'reduced' | 'culled'

export interface LodRanges {
  /** Within this distance an actor gets full detail. */
  full: number
  /** Within this distance it still animates; beyond it is culled. */
  reduced: number
}

const RANGES: Record<EffectiveTier, LodRanges> = {
  low: { full: 12, reduced: 26 },
  medium: { full: 20, reduced: 40 },
  high: { full: 30, reduced: 55 },
}

export function lodRanges(tier: EffectiveTier): LodRanges {
  return RANGES[tier] ?? RANGES.medium
}

export function lodFor(distance: number, tier: EffectiveTier): LodLevel {
  if (!Number.isFinite(distance) || distance < 0) return 'culled'
  const ranges = lodRanges(tier)
  if (distance <= ranges.full) return 'full'
  if (distance <= ranges.reduced) return 'reduced'
  return 'culled'
}

/** Extra metres an actor must travel past a boundary before its LOD changes. */
export const LOD_HYSTERESIS_M = 2

const ORDER: Record<LodLevel, number> = { culled: 0, reduced: 1, full: 2 }

/**
 * Sticky LOD: the same thresholds as `lodFor`, but a level only changes once
 * the actor is `margin` metres past the boundary. Without this, someone
 * pacing near the full/reduced line toggles face detail, shadows and gaze
 * every frame. Upgrades need the tighter (closer) distance, downgrades the
 * looser one, so the previous level is always a valid anchor.
 */
export function lodWithHysteresis(
  distance: number,
  tier: EffectiveTier,
  previous: LodLevel = 'full',
  margin = LOD_HYSTERESIS_M,
): LodLevel {
  if (!Number.isFinite(distance) || distance < 0) return 'culled'
  const fresh = lodFor(distance, tier)
  if (fresh === previous) return previous
  const ranges = lodRanges(tier)
  const m = Math.max(0, margin)
  // Widened band in the direction we are leaving: upgrades must happen
  // `margin` metres *inside* the new level, downgrades `margin` past it.
  const widened = ORDER[fresh] > ORDER[previous]
    ? lodFor(distance + m, tier)
    : lodFor(Math.max(0, distance - m), tier)
  return widened === fresh ? fresh : previous
}

/** Whether an actor at this distance should update its skeletal animation. */
export function shouldAnimate(distance: number, tier: EffectiveTier): boolean {
  return lodFor(distance, tier) !== 'culled'
}

/**
 * Facade streaming radius (R2 A2): a destination facade is a whole Group
 * of ~12 meshes plus a canvas sign texture, so it streams in only within
 * the tier's `reduced` actor range. The previous +35 m radius kept 23 of
 * 24 facades resident at the spawn view (2,881 calls measured); popping
 * is masked by the Lane's fog falloff and the short avenue sightlines.
 */
export function facadeVisible(distance: number, tier: EffectiveTier): boolean {
  if (!Number.isFinite(distance) || distance < 0) return false
  return distance <= lodRanges(tier).reduced
}

/**
 * Backdrop filler buildings stream in tighter than real facades (R2 A2):
 * they are background massing behind the destination row, so they appear
 * at `reduced - 5` m instead of the facade range.
 */
export function backdropVisible(distance: number, tier: EffectiveTier): boolean {
  if (!Number.isFinite(distance) || distance < 0) return false
  return distance <= lodRanges(tier).reduced - 5
}

/** Whether cheap-but-nice details (gaze, emotes, dust) are worth updating. */
export function wantsDetail(distance: number, tier: EffectiveTier): boolean {
  return lodFor(distance, tier) === 'full'
}
