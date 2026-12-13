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
}
