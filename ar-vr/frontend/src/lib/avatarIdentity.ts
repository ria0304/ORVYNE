import type { AvatarProps } from '../game/avatar/types'

/**
 * One body, everywhere (Phase 2.1).
 *
 * Home, street, mall, the fitting room, the wardrobe and the jewellery display all draw the player with
 * `createAvatar(avatarProps, outfit)`. This module gives that body a stable identity so a surface can prove it is
 * drawing the saved avatar rather than a stand-in, and so tests can assert that every surface agrees.
 *
 * The key covers everything that changes the drawn body: type, colours, and the saved model spec (skin, hair,
 * proportions). It deliberately excludes the outfit, because the outfit is layered on top of the same body.
 */
export type AvatarSurface =
  | 'home'
  | 'street'
  | 'mall'
  | 'fitting-room'
  | 'wardrobe'
  | 'jewellery'
  | 'studio'
  | 'mirror'
  | 'photo-mode'

export const AVATAR_SURFACES: readonly AvatarSurface[] = [
  'home',
  'street',
  'mall',
  'fitting-room',
  'wardrobe',
  'jewellery',
  'studio',
  'mirror',
  'photo-mode',
]

const hex = (value: number): string => (value >>> 0).toString(16).padStart(6, '0')
const fixed = (value: number | undefined, fallback: number): string => (Number.isFinite(value) ? (value as number) : fallback).toFixed(3)

export function avatarBodyKey(props: Pick<AvatarProps, 'type' | 'primary' | 'secondary' | 'modelSpec'>): string {
  const spec = props.modelSpec ?? null
  const body = spec?.body
  const parts = [
    props.type,
    hex(props.primary),
    hex(props.secondary),
    spec ? `spec:${spec.fingerprint ?? 'nofp'}` : 'spec:none',
    spec ? spec.palette.skin : '-',
    spec ? `${spec.hair.style}:${spec.hair.color}` : '-',
    fixed(body?.height_m, 1.72),
    fixed(body?.build, 1),
    fixed(body?.shoulder_width, 1),
    fixed(body?.head_scale, 1),
    fixed(body?.leg_length, 1),
    // Priority 2 face: same saved face everywhere, or the bodies differ.
    spec?.face?.brow ?? 'soft',
    fixed(spec?.face?.nose_scale, 1),
    spec?.face?.mouth ?? 'soft',
    spec?.face?.eye_color ?? '-',
    spec?.face?.blush ? 'blush' : '-',
  ]
  return parts.join('|')
}

/** True when two avatar props would draw the same body (the outfit is not part of the body). */
export function sameBody(a: AvatarProps, b: AvatarProps): boolean {
  return avatarBodyKey(a) === avatarBodyKey(b)
}

/** Derived from avatarBodyKey for quick cross-surface identity comparison. */
export function identityHash(props: Pick<AvatarProps, 'type' | 'primary' | 'secondary' | 'modelSpec'>): string {
  return avatarBodyKey(props).substring(0, 16)
}

/**
 * The single source of truth each surface reads. Surfaces must pass the saved `avatarProps` straight through; they
 * must not rebuild a partial copy (a copy without `modelSpec` draws a different, generic body).
 */
export function bodyForSurface(saved: AvatarProps, _surface: AvatarSurface): AvatarProps {
  return saved
}

/** True when a copy of the avatar props lost the saved model spec, i.e. it would draw a generic body. */
export function lostSavedBody(saved: AvatarProps, copy: Pick<AvatarProps, 'type' | 'primary' | 'secondary' | 'modelSpec'>): boolean {
  return !!saved.modelSpec && !copy.modelSpec
}
