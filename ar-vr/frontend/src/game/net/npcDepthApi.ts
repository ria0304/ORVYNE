/**
 * Frontend client for the backend NPC-depth (A3) and Luna autonomy (A4)
 * endpoints. The server stays authoritative: these wrappers only build the
 * requests and type the responses.
 */
import { api, qs } from '../../lib/api'

export interface NpcDepthPersona {
  id: string
  name: string
  archetype: 'shopkeeper' | 'shopper' | 'socialiser'
  role: string
  home_place: string
  traits: Record<string, number>
  goal: { kind: string; target?: number; label: string; progress?: number }
}

export interface NpcDeepStateSummary {
  name?: string
  archetype?: string
  activity?: string
  place?: string
  mood?: number
  emotion?: string | null
  relationship?: string
  bond?: number
  hour?: number
  weather?: string
  interactions?: number
  friendship_points?: number
  top_memory?: string | null
}

export interface NpcUnifiedDeepState {
  npc_id: string
  source: 'npc_life' | 'npc_depth' | string
  canonical_source: string
  sources: { life: boolean; depth: boolean; legacy: boolean }
  summary: NpcDeepStateSummary
  life: Record<string, unknown> | null
  player: Record<string, unknown>
  legacy: Record<string, unknown>
  network: Record<string, string>
  needs: Record<string, number>
  memories: Array<Record<string, unknown>>
}

export interface NpcDepthState {
  npc_id: string
  name: string
  archetype: string
  role: string
  traits: Record<string, number>
  goal: { kind: string; target?: number; label: string; progress?: number }
  mood: number
  energy: number
  schedule: { activity: string; place: string; segment_start: number; next_change_hour: number }
  weather: string
  world_signals: Record<string, unknown>
  relationship: 'friend' | 'neutral' | 'rival'
  affinity: number
  interactions: number
  gifts: number
  shop_open: boolean
  stock: number
  bags_carried: number
  seen_outfits: string[]
  memories: Array<Record<string, unknown>>
  npc_relationships: Record<string, string>
  outfit_hint: Record<string, unknown>
  llm_used: boolean
  dialogue?: string
  deep_state?: NpcUnifiedDeepState
}

export interface NpcDepthInteractBody {
  kind?: 'chat' | 'gift' | 'buy' | 'help'
  outfit?: string
  gift?: boolean
  hour?: number
  weather?: string
}

export async function npcDepthPersonas(): Promise<{ personas: NpcDepthPersona[]; count: number }> {
  return api('/api/npc-depth/personas')
}

export async function npcDepthState(
  npcId: string,
  params: { hour?: number; weather?: string; district?: string } = {},
): Promise<NpcDepthState> {
  const query = qs({
    npc_id: npcId,
    hour: params.hour,
    weather: params.weather,
    district: params.district,
  })
  return api<NpcDepthState>(`/api/npc-depth/state${query}`)
}

export async function npcDepthInteract(
  npcId: string,
  body: NpcDepthInteractBody = {},
): Promise<NpcDepthState> {
  return api<NpcDepthState>(`/api/npc-depth/interact?npc_id=${encodeURIComponent(npcId)}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export interface LunaAutonomyContextInput {
  activity: 'on_foot' | 'driving' | 'shopping' | 'venue' | 'home' | 'home_visit'
  location: string
  place_name?: string | null
  weather?: string
  hour?: number | null
  distance?: number
  same_place?: boolean
  mission_title?: string | null
}

export interface LunaAutonomyContextResponse {
  behaviour: { mode: string; activity: string; location: string; reason: string; llm_used: boolean }
  speech: string
  world_signals: Record<string, unknown>
  clock: Record<string, unknown>
  llm_used: boolean
}

export async function lunaAutonomyContext(input: LunaAutonomyContextInput): Promise<LunaAutonomyContextResponse> {
  return api<LunaAutonomyContextResponse>('/api/luna/autonomy/context', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}
