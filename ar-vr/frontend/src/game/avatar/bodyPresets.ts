/**
 * Parametric body presets + one resolver for every avatar context (A1).
 *
 * Capability label is honest by construction: bodies are parametric or
 * photo-derived-parametric, never photogrammetry. `resolveForContext`
 * returns the *same* proportions and outfit in all six contexts
 * (lane, venue, home, tryon, velaris, remote) — context may only change
 * rendering flags (turntable, first-person hide), never the body itself.
 * Garment ease grows with build so clothing does not clip on larger builds.
 */
import type { AvatarModelSpec } from '../../lib/avatarModel'
import type { AvatarOutfitPiece } from '../../lib/avatar'

export type AvatarContext = 'lane' | 'venue' | 'home' | 'tryon' | 'velaris' | 'remote'
export const AVATAR_CONTEXTS: AvatarContext[] = ['lane', 'venue', 'home', 'tryon', 'velaris', 'remote']

export const CAPABILITY_LABEL = 'Parametric / photo-derived body — not photogrammetry.'

export interface BodyPreset {
  id: string
  label: string
  heightM: number
  build: number
  shoulderWidth: number
  headScale: number
  legLength: number
}

export const BODY_PRESETS: BodyPreset[] = [
  { id: 'petite', label: 'Petite', heightM: 1.52, build: 0.85, shoulderWidth: 0.88, headScale: 0.95, legLength: 0.92 },
  { id: 'standard', label: 'Standard', heightM: 1.72, build: 1.0, shoulderWidth: 1.0, headScale: 1.0, legLength: 1.0 },
  { id: 'tall', label: 'Tall', heightM: 1.92, build: 1.0, shoulderWidth: 1.05, headScale: 1.0, legLength: 1.12 },
  { id: 'broad', label: 'Broad', heightM: 1.78, build: 1.22, shoulderWidth: 1.2, headScale: 1.02, legLength: 0.98 },
  { id: 'compact', label: 'Compact', heightM: 1.62, build: 1.1, shoulderWidth: 0.95, headScale: 1.12, legLength: 0.88 },
]

export function presetById(id?: string | null): BodyPreset {
  return BODY_PRESETS.find(p => p.id === id) ?? BODY_PRESETS[1]
}

/** Extra garment ease (metres) so a larger build does not clip through cloth. */
export function easeForBuild(build: number): number {
  return Math.max(0, (build - 1) * 0.09)
}

export interface ResolvedAvatar {
  context: AvatarContext
  body: BodyPreset & { heightM: number }
  proportions: { heightM: number; build: number; shoulderWidth: number; headScale: number; legLength: number }
  outfit: AvatarOutfitPiece[]
  capabilityLabel: string
  method: string
}

/**
 * Resolve spec+outfit for a context. A saved model spec always wins over a
 * preset (photo-derived/manual bodies stay consistent); the preset only
 * fills in when there is no spec. Outfit pieces get build-based ease added
 * uniformly in every context.
 */
export function resolveForContext(
  spec: AvatarModelSpec | null,
  outfit: AvatarOutfitPiece[],
  context: AvatarContext,
  presetId?: string | null,
): ResolvedAvatar {
  void context // context intentionally does not alter body/outfit (consistency guarantee)
  const preset = presetById(presetId)
  const proportions = spec
    ? {
        heightM: spec.body.height_m, build: spec.body.build,
        shoulderWidth: spec.body.shoulder_width, headScale: spec.body.head_scale,
        legLength: spec.body.leg_length,
      }
    : {
        heightM: preset.heightM, build: preset.build, shoulderWidth: preset.shoulderWidth,
        headScale: preset.headScale, legLength: preset.legLength,
      }
  const ease = easeForBuild(proportions.build)
  const resolvedOutfit = outfit.map(piece => ({
    ...piece,
    easeMetres: Math.max(0, piece.easeMetres ?? 0) + ease,
  }))
  return {
    context,
    body: preset,
    proportions,
    outfit: resolvedOutfit,
    capabilityLabel: CAPABILITY_LABEL,
    method: spec?.method ?? 'manual-parametric-v1',
  }
}

import type { AvatarModelSpec } from '../../lib/avatarModel'

export interface BodyPresetPatch {
  height_m: number
  build: number
  shoulderWidth: number
  headScale: number
  legLength: number
}

/** The five manual body controls that make up one preset. */
export function presetPatch(preset: BodyPreset): BodyPresetPatch {
  return {
    height_m: preset.heightM,
    build: preset.build,
    shoulderWidth: preset.shoulderWidth,
    headScale: preset.headScale,
    legLength: preset.legLength,
  }
}

/** True when every body control already matches the preset. */
export function presetMatches(preset: BodyPreset, body: AvatarModelSpec['body']): boolean {
  const patch = presetPatch(preset)
  return (
    Math.abs(body.height_m - patch.height_m) < 0.005 &&
    Math.abs(body.build - patch.build) < 0.005 &&
    Math.abs(body.shoulder_width - patch.shoulderWidth) < 0.005 &&
    Math.abs(body.head_scale - patch.headScale) < 0.005 &&
    Math.abs(body.leg_length - patch.legLength) < 0.005
  )
}
