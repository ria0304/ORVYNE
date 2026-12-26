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
  full_body_image?: string | null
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
        // Provenance for the shared avatar: catalogue jewellery must arrive
        // as its catalogue id so the gateway can enforce ownership.
        source: item.source ?? (item.item_id.startsWith('velaris-') ? 'velaris' : 'custom'),
        item_id: item.item_id,
        name: item.name,
        category: item.category,
        color: item.color,
        // Photo texture persists only for http(s) references — the gateway
        // rejects inline data: URLs in the outfit record by design.
        preview_url: item.image_url?.startsWith('http') ? item.image_url : null,
        asset_url: item.asset_url?.startsWith('http') ? item.asset_url : null,
        metadata: {
          starter_look: look.id,
          ...(item.fabric ? { fabric: item.fabric } : {}),
          ...(item.size ? { size: item.size } : {}),
          ...(typeof item.ease === 'number' ? { ease_metres: item.ease } : {}),
          ...(item.metadata ?? {}),
        },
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

export interface SubmitContext {
  location_id: string
  weather?: string
  hour?: number
  day_index?: number
  ngPlus?: boolean
  elapsedSeconds?: number
}

export async function submitLook(id: string, look: Look, context?: SubmitContext) {
  return api<{
    success: boolean
    replayed: boolean
    mission: GameState['missions'][number]
    rating: Rating
    rewards: RewardResult
    xp_awarded?: number
    client_reaction?: { giver: string; line: string; mood: string; stars: number }
  }>(`/api/game/missions/${encodeURIComponent(id)}/complete`, {
    method: 'POST',
    body: JSON.stringify({
      location_id: context?.location_id ?? 'neighbour-studio',
      weather: context?.weather ?? '',
      hour: context?.hour ?? null,
      day_index: context?.day_index ?? null,
      ng_plus: context?.ngPlus ?? false,
      elapsed_seconds: context?.elapsedSeconds ?? null,
      items: look.items.map(item => ({
        slot: item.slot,
        source: item.source ?? 'custom',
        item_id: item.item_id,
        name: item.name,
        category: item.category,
        color: item.color,
        preview_url: item.image_url ?? null,
        asset_url: item.asset_url ?? null,
        metadata: {
          ...(item.metadata ?? {}),
          starter_look: look.id,
          ...(item.fabric ? { fabric: item.fabric } : {}),
          ...(typeof item.ease === 'number' ? { ease_metres: item.ease } : {}),
        },
      })),
    }),
  })
}

export const profileToAvatar = avatarFromProfile


export interface NpcTalkPayload {
  items: Look['items']
  hour: number
  weather: string
  day_index: number
  location_id: string
  location_label: string
  scheduled_line: string
  activity: string
  /** Meaningful world moments the neighbour should remember. */
  world_events?: { kind: string; label: string; day?: number | null; location?: string }[]
}

export interface NpcTalkResult {
  success: boolean
  npc_id: string
  name: string
  reply: string
  kind: 'none' | 'new' | 'repeat' | 'favourite'
  bonus_points: number
  points: number
  level: number
  talks: number
  memories?: { kind: string; label: string; day: number | null; location: string }[]
  remembered?: { kind: string; label: string; day: number | null; location: string }[]
}

/** Talk with a Lane neighbour; the gateway owns friendship + outfit memory. */
export async function talkToNpc(npcId: string, payload: NpcTalkPayload): Promise<NpcTalkResult> {
  return api<NpcTalkResult>(`/api/game/npcs/${encodeURIComponent(npcId)}/talk`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
