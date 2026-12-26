import { api } from '../../lib/api'
import type { AvatarIdentityProfile } from '../../lib/avatarProfile'
import type { AvatarOutfitItem } from '../../lib/avatarOutfit'

/**
 * Canonical appearance spec returned by GET /api/identity/appearance.
 *
 * The gateway resolves the durable avatar profile and equipped rows into one
 * render model; consumers must not stitch avatar and outfit from separate
 * endpoints. The `avatar` shape matches GET /api/identity/avatar exactly.
 */
export interface AppearanceSpec {
  user_id: string
  avatar: AvatarIdentityProfile
  items: AvatarOutfitItem[]
  slots: Record<string, AvatarOutfitItem>
  saved: boolean
  /** Content hash: changes iff the rendered appearance changes. */
  version?: string
}

export async function loadAppearance(): Promise<AppearanceSpec> {
  return api<AppearanceSpec>('/api/identity/appearance')
}
