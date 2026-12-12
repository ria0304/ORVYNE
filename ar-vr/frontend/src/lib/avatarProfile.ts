import type { AvatarColors, AvatarProps, AvatarType } from '../components/AvatarCustomisation'
import { normalizeAvatarModel } from './avatarModel'

/** Shape returned by GET /api/identity/avatar. */
export interface AvatarIdentityProfile {
  saved?: boolean
  display_name?: string
  avatar_type?: string
  primary_color?: string
  secondary_color?: string
  full_body_image?: string | null
  model_spec?: unknown
}

export const DEFAULT_AVATAR_COLORS: AvatarColors = { primary: 0x6c5ce7, secondary: 0xa29bfe }

const AVATAR_TYPES: readonly AvatarType[] = ['human', 'elf', 'cat', 'dog']

function hexColor(value: string | undefined, fallback: number): number {
  const parsed = Number.parseInt(String(value ?? '').replace('#', ''), 16)
  return Number.isFinite(parsed) ? parsed : fallback
}

export function avatarFromProfile(profile: AvatarIdentityProfile): AvatarProps {
  const type = AVATAR_TYPES.includes(profile.avatar_type as AvatarType)
    ? (profile.avatar_type as AvatarType)
    : 'human'
  const modelSpec = normalizeAvatarModel(profile.model_spec)
  return {
    type,
    primary: hexColor(modelSpec?.palette.top ?? profile.primary_color, DEFAULT_AVATAR_COLORS.primary),
    secondary: hexColor(modelSpec?.palette.accent ?? profile.secondary_color, DEFAULT_AVATAR_COLORS.secondary),
    fullBodyImage: profile.full_body_image ?? undefined,
    modelSpec,
  }
}

/** The fields the auto-save writes. Equal keys mean there is nothing to save. */
export function identityFields(avatar: Pick<AvatarProps, 'type' | 'primary' | 'secondary'>) {
  const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
  return {
    avatar_type: avatar.type,
    primary_color: hex(avatar.primary),
    secondary_color: hex(avatar.secondary),
  }
}

export const identityKey = (avatar: Pick<AvatarProps, 'type' | 'primary' | 'secondary'>) =>
  JSON.stringify(identityFields(avatar))
