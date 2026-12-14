import { api } from './api'
import { isSafeGlbUrl } from './avatarRig'

/**
 * Face customisation (Priority 2) — canonicalised identically by the
 * frontend normaliser and the backend `canonical_manual_spec`, so a face
 * saved in the creator is the face drawn everywhere (home, wardrobe,
 * fitting room, jewellery, multiplayer presence).
 */
export interface AvatarFaceSpec {
  brow: 'soft' | 'strong' | 'arched'
  nose_scale: number
  mouth: 'soft' | 'full' | 'wide'
  eye_color: string
  blush: boolean
}

export const DEFAULT_AVATAR_FACE: AvatarFaceSpec = {
  brow: 'soft',
  nose_scale: 1,
  mouth: 'soft',
  eye_color: '#33241a',
  blush: false,
}

export interface AvatarModelSpec {
  schema: string
  method: string
  model_format: string
  generated_from?: string
  body: {
    height_m: number
    build: number
    shoulder_width: number
    head_scale: number
    leg_length: number
  }
  palette: { skin: string; hair: string; top: string; bottom: string; accent: string }
  hair: { style: 'short' | 'medium' | 'long'; color: string }
  /** Optional on legacy specs; normalizeAvatarModel always fills defaults. */
  face?: AvatarFaceSpec
  outfit: { top: string; bottom: string }
  source?: { width?: number; height?: number; subject_box?: number[]; aspect?: number }
  limitations: string[]
  fingerprint?: string
  fallback_reason?: string
  /** Optional uploaded GLB body. Used only when its skeleton passes `verifyRig`. */
  glb_url?: string
}

const HEX = /^#[0-9a-fA-F]{6}$/
const num = (value: unknown, fallback: number, low: number, high: number): number => {
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? Math.max(low, Math.min(high, parsed)) : fallback
}
const color = (value: unknown, fallback: string): string =>
  typeof value === 'string' && HEX.test(value) ? value.toLowerCase() : fallback

/** Normalise the optional face section; legacy specs without one get defaults. */
export function normalizeAvatarFace(value: unknown): AvatarFaceSpec {
  const raw = (value && typeof value === 'object' ? value : {}) as Record<string, unknown>
  return {
    brow: raw.brow === 'strong' || raw.brow === 'arched' ? raw.brow : 'soft',
    nose_scale: num(raw.nose_scale, 1, 0.8, 1.3),
    mouth: raw.mouth === 'full' || raw.mouth === 'wide' ? raw.mouth : 'soft',
    eye_color: color(raw.eye_color, DEFAULT_AVATAR_FACE.eye_color),
    blush: raw.blush === true,
  }
}

export function normalizeAvatarModel(value: unknown): AvatarModelSpec | null {
  if (!value || typeof value !== 'object') return null
  const row = value as Record<string, unknown>
  if (row.schema !== 'orvyne.avatar/1') return null
  const palette = (row.palette ?? {}) as Record<string, unknown>
  const body = (row.body ?? {}) as Record<string, unknown>
  const hair = (row.hair ?? {}) as Record<string, unknown>
  const outfit = (row.outfit ?? {}) as Record<string, unknown>
  const style = hair.style === 'short' || hair.style === 'long' ? hair.style : 'medium'
  return {
    schema: 'orvyne.avatar/1',
    method: typeof row.method === 'string' ? row.method : 'photo-derived-parametric-v1',
    model_format: typeof row.model_format === 'string' ? row.model_format : 'parametric-v1',
    generated_from: typeof row.generated_from === 'string' ? row.generated_from : undefined,
    body: {
      height_m: num(body.height_m, 1.72, 1.4, 2.1),
      build: num(body.build, 1, 0.8, 1.25),
      shoulder_width: num(body.shoulder_width, 1, 0.8, 1.25),
      head_scale: num(body.head_scale, 1, 0.85, 1.2),
      leg_length: num(body.leg_length, 1, 0.85, 1.2),
    },
    palette: {
      skin: color(palette.skin, '#e8b899'),
      hair: color(palette.hair, '#3c302a'),
      top: color(palette.top, '#6c5ce7'),
      bottom: color(palette.bottom, '#23283a'),
      accent: color(palette.accent, '#a29bfe'),
    },
    hair: { style, color: color(hair.color, color(palette.hair, '#3c302a')) },
    face: normalizeAvatarFace(row.face),
    outfit: {
      top: color(outfit.top, color(palette.top, '#6c5ce7')),
      bottom: color(outfit.bottom, color(palette.bottom, '#23283a')),
    },
    source: row.source && typeof row.source === 'object' ? row.source as AvatarModelSpec['source'] : undefined,
    limitations: Array.isArray(row.limitations) ? row.limitations.filter((x): x is string => typeof x === 'string') : [],
    fingerprint: typeof row.fingerprint === 'string' ? row.fingerprint : undefined,
    fallback_reason: typeof row.fallback_reason === 'string' ? row.fallback_reason : undefined,
    glb_url: isSafeGlbUrl(row.glb_url) ? row.glb_url : undefined,
  }
}

/** A neutral parametric body used when the player edits identity by hand instead of from a photo. */
export function defaultAvatarSpec(): AvatarModelSpec {
  const spec = normalizeAvatarModel({
    schema: 'orvyne.avatar/1',
    method: 'manual-parametric-v1',
    model_format: 'parametric-v1',
    body: { height_m: 1.72, build: 1, shoulder_width: 1, head_scale: 1, leg_length: 1 },
    palette: { skin: '#e8b899', hair: '#3c302a', top: '#6c5ce7', bottom: '#23283a', accent: '#a29bfe' },
    hair: { style: 'medium', color: '#3c302a' },
    face: { ...DEFAULT_AVATAR_FACE },
    outfit: { top: '#6c5ce7', bottom: '#23283a' },
    limitations: [],
  })
  // normalizeAvatarModel only returns null for a non-object/wrong schema.
  return spec as AvatarModelSpec
}

export interface ManualAvatarPatch {
  skin?: string
  hairColor?: string
  hairStyle?: AvatarModelSpec['hair']['style']
  height_m?: number
  build?: number
  shoulderWidth?: number
  headScale?: number
  legLength?: number
  top?: string
  bottom?: string
  accent?: string
  face?: Partial<AvatarFaceSpec>
}

/**
 * Apply hand edits (skin, hair, height, build …) to a spec, starting from the
 * default body when there is no generated one. The result always passes
 * through the same normaliser as server specs, so ranges/colours are clamped
 * identically everywhere the body is drawn.
 */
export function withManualAvatarSpec(base: AvatarModelSpec | null, patch: ManualAvatarPatch): AvatarModelSpec {
  const start = base ?? defaultAvatarSpec()
  const candidate = {
    ...start,
    method: base ? start.method : 'manual-parametric-v1',
    palette: {
      ...start.palette,
      ...(patch.skin ? { skin: patch.skin } : {}),
      ...(patch.hairColor ? { hair: patch.hairColor } : {}),
      ...(patch.top ? { top: patch.top } : {}),
      ...(patch.bottom ? { bottom: patch.bottom } : {}),
      ...(patch.accent ? { accent: patch.accent } : {}),
    },
    hair: {
      ...start.hair,
      ...(patch.hairColor ? { color: patch.hairColor } : {}),
      ...(patch.hairStyle ? { style: patch.hairStyle } : {}),
    },
    face: {
      ...(start.face ?? DEFAULT_AVATAR_FACE),
      ...(patch.face ?? {}),
    },
    outfit: {
      ...start.outfit,
      ...(patch.top ? { top: patch.top } : {}),
      ...(patch.bottom ? { bottom: patch.bottom } : {}),
    },
    body: {
      ...start.body,
      ...(patch.height_m !== undefined ? { height_m: patch.height_m } : {}),
      ...(patch.build !== undefined ? { build: patch.build } : {}),
      ...(patch.shoulderWidth !== undefined ? { shoulder_width: patch.shoulderWidth } : {}),
      ...(patch.headScale !== undefined ? { head_scale: patch.headScale } : {}),
      ...(patch.legLength !== undefined ? { leg_length: patch.legLength } : {}),
    },
  }
  return normalizeAvatarModel(candidate) ?? start
}

export interface AvatarGenerationResponse {
  success: boolean
  generation_status: string
  model_format: string
  model_spec: AvatarModelSpec | null
}

export async function generateAvatar(photoDataUrl?: string): Promise<AvatarGenerationResponse> {
  const result = await api<{ success?: boolean; generation_status?: string; model_format?: string; model_spec?: unknown }>(
    '/api/avatar/generate',
    { method: 'POST', body: JSON.stringify(photoDataUrl ? { full_body_image: photoDataUrl } : {}) },
  )
  return {
    success: !!result?.success,
    generation_status: String(result?.generation_status ?? 'unknown'),
    model_format: String(result?.model_format ?? 'parametric-v1'),
    model_spec: normalizeAvatarModel(result?.model_spec),
  }
}

export async function loadAvatarModel(): Promise<AvatarModelSpec | null> {
  const result = await api<{ model_spec?: unknown }>('/api/avatar/model')
  return normalizeAvatarModel(result?.model_spec)
}

/** Persist hand-edited proportions/skin/hair. The gateway canonicalises and fingerprints the spec server-side. */
export async function saveAvatarModel(spec: AvatarModelSpec): Promise<AvatarModelSpec | null> {
  const result = await api<{ model_spec?: unknown }>('/api/avatar/model', {
    method: 'PUT',
    body: JSON.stringify({ model_spec: normalizeAvatarModel(spec) ?? spec }),
  })
  return normalizeAvatarModel(result?.model_spec)
}

/** Use (or, with null, remove) an uploaded GLB as the avatar body. The browser verifies the skeleton before drawing it. */
export async function saveGlbAvatar(glbUrl: string | null): Promise<AvatarModelSpec | null> {
  const result = await api<{ model_spec?: unknown }>('/api/avatar/glb', {
    method: 'PUT',
    body: JSON.stringify({ glb_url: glbUrl }),
  })
  return normalizeAvatarModel(result?.model_spec)
}
