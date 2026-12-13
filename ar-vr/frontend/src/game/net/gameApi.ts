import { api } from '../../lib/api'
import { avatarFromProfile, type AvatarIdentityProfile } from '../../lib/avatarProfile'
import type { AvatarOutfitItem } from '../../lib/avatarOutfit'
import type { GameState, Look, Rating, RewardResult } from '../state/types'

export interface OutfitResponse {
  saved: boolean
  items: AvatarOutfitItem[]
}

export async function loadGameState(): Promise<GameState> {
  return api<GameState>('/api/game/state')
}

export async function loadAvatar(): Promise<AvatarIdentityProfile> {
  return api<AvatarIdentityProfile>('/api/identity/avatar')
}

export async function saveAvatar(input: {
  display_name: string
  avatar_type: string
  primary_color: string
  secondary_color: string
}): Promise<AvatarIdentityProfile> {
  return api<AvatarIdentityProfile>('/api/identity/avatar', {
    method: 'PUT',
    body: JSON.stringify(input),
  })
}

export async function loadOutfit(): Promise<OutfitResponse> {
  return api<OutfitResponse>('/api/identity/outfit')
}

export async function saveOutfit(look: Look): Promise<OutfitResponse> {
  return api<OutfitResponse>('/api/identity/outfit', {
    method: 'PUT',
    body: JSON.stringify({
      items: look.items.map(item => ({
        slot: item.slot,
        source: 'custom',
        item_id: item.item_id,
        name: item.name,
        category: item.category,
        color: item.color,
        metadata: { starter_look: look.id },
      })),
    }),
  })
}

export async function acceptMission(id: string) {
  return api<{ success: boolean; mission: GameState['missions'][number] }>(
    `/api/game/missions/${encodeURIComponent(id)}/accept`,
    { method: 'POST' },
  )
}

export async function submitLook(id: string, look: Look) {
  return api<{
    success: boolean
    replayed: boolean
    mission: GameState['missions'][number]
    rating: Rating
    rewards: RewardResult
    xp_awarded?: number
  }>(`/api/game/missions/${encodeURIComponent(id)}/complete`, {
    method: 'POST',
    body: JSON.stringify({
      location_id: 'neighbour-studio',
      items: look.items.map(item => ({
        slot: item.slot,
        category: item.category,
        item_id: item.item_id,
        name: item.name,
        color: item.color,
      })),
    }),
  })
}

export const profileToAvatar = avatarFromProfile
