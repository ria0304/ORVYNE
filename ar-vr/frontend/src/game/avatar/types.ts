import type { AvatarModelSpec } from '../../lib/avatarModel'

export type AvatarType = 'human' | 'elf' | 'cat' | 'dog'

export interface AvatarColors {
  primary: number
  secondary: number
}

export interface AvatarProps {
  type: AvatarType
  primary: number
  secondary: number
  fullBodyImage?: string
  modelSpec?: AvatarModelSpec | null
  /** Pack 2 preview-only scale multipliers (device-local; clamped in characterLife). */
  heightScale?: number
  buildScale?: number
  /** Parametric body preset id (see game/avatar/bodyPresets); spec wins when present. */
  bodyPreset?: string
}
