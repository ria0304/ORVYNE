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

/** Whether an actor at this distance should update its skeletal animation. */
export function shouldAnimate(distance: number, tier: EffectiveTier): boolean {
  return lodFor(distance, tier) !== 'culled'
}

/** Whether cheap-but-nice details (gaze, emotes, dust) are worth updating. */
export function wantsDetail(distance: number, tier: EffectiveTier): boolean {
  return lodFor(distance, tier) === 'full'
}
