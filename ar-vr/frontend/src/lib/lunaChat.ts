import { api } from './api'

export type LunaChatMode = 'mock' | 'live'

export interface LunaCapabilities {
  mode: LunaChatMode
  provider: string
  source: string
  intents: string[]
  conversation_history: boolean
  authenticated: boolean
}

export interface LunaChatResponse {
  reply: string
  outfits?: unknown
  gap_analysis?: unknown
  mode: LunaChatMode
  source: string
  intent: string
  intent_detail?: {
    resolved: string
    detected: string
    confidence: number
    signals: Record<string, number>
    should_clarify: boolean
    clarification?: string
  }
  fixture_id?: string | null
  warnings?: string[]
  context?: unknown
  memory?: {
    enabled: boolean
    status: string
    memories: unknown[]
  }
  /** A world action Luna staged or ran from the conversation itself. */
  tool_action?: LunaToolResult & {
    requested_tool?: string
    note?: string
  }
}

export interface LunaHistoryMessage {
  role: 'user' | 'assistant'
  text: string
  intent?: string | null
  created_at?: string | null
}

export interface LunaHistoryResponse {
  messages: LunaHistoryMessage[]
  mode: LunaChatMode
  source: string
  conversation_history: boolean
}

export interface LunaMemory {
  memory_id: string
  user_id: string
  category: string
  content: string
  source: string | null
  confidence: string
  importance: number
  expires_at: string | null
  approved: boolean
  updated_at: string
  created_at: string
}

export interface LunaMemoryList {
  memories: LunaMemory[]
  total: number
}

export interface LunaMemoryCreate {
  category?: string
  content: string
  source?: string
  confidence?: string
  importance?: number
  expires_in_days?: number
  approved?: boolean
}

export interface LunaMemoryUpdate {
  content?: string
  category?: string
  confidence?: string
  importance?: number
  expires_in_days?: number
  approved?: boolean
}

export interface LunaMemoryOptOut {
  user_id: string
  memory_enabled: boolean
  updated_at: string | null
}

export interface LunaProactiveSuggestion {
  category: string
  title: string
  body: string
  relevance: number
  action?: string
  action_args?: unknown
}

export interface LunaProactiveResponse {
  suggestions: LunaProactiveSuggestion[]
  quiet_mode: boolean
  enabled: boolean
}

export interface LunaProactiveConfig {
  enabled: boolean
  quiet_mode: boolean
  categories: Record<string, boolean>
}

export interface LunaToolSpec {
  name: string
  description: string
  input_schema: unknown
  permission: string
  category: string
}

export interface LunaToolResult {
  ok: boolean
  tool: string
  data?: unknown
  error?: string
  confirmation_required?: boolean
  confirmation_token?: string | null
  confirmation_prompt?: string | null
}

export async function getLunaCapabilities(): Promise<LunaCapabilities> {
  return api<LunaCapabilities>('/api/luna/capabilities')
}

export async function getLunaHistory(): Promise<LunaHistoryResponse> {
  return api<LunaHistoryResponse>('/api/luna/history')
}

export type LunaWorldZone = 'orvyne-lane' | 'home' | 'galleria-ground' | 'galleria-level-1' | 'galleria-level-2' | `venue:${string}`

let currentZone: LunaWorldZone | null = null
let currentActivity: string | null = null
/** Set by the world view so Luna's answers can refer to where the player actually is. */
export function setLunaWorldZone(zone: LunaWorldZone | null): void { currentZone = zone }

/** Tell Luna what the player is doing right now (shopping, dancing, editing). */
export function setLunaWorldActivity(activity: string | null): void {
  const clean = activity?.trim().replace(/\s+/g, ' ').slice(0, 80)
  currentActivity = clean || null
}
export function mallZone(level: number): LunaWorldZone {
  return level >= 2 ? 'galleria-level-2' : level === 1 ? 'galleria-level-1' : 'galleria-ground'
}

export async function askLuna(message: string, intent?: string): Promise<LunaChatResponse> {
  return api<LunaChatResponse>('/api/luna/chat', {
    method: 'POST',
    body: JSON.stringify({
      message,
      ...(intent ? { intent } : {}),
      ...(currentZone ? { zone: currentZone } : {}),
      ...(currentActivity ? { activity: currentActivity } : {}),
    }),
  })
}

export async function listLunaMemory(params?: {
  category?: string
  approved_only?: boolean
  limit?: number
  offset?: number
}): Promise<LunaMemoryList> {
  const sp = new URLSearchParams()
  if (params?.category) sp.set('category', params.category)
  if (params?.approved_only != null) sp.set('approved_only', String(params.approved_only))
  if (params?.limit != null) sp.set('limit', String(params.limit))
  if (params?.offset != null) sp.set('offset', String(params.offset))
  return api<LunaMemoryList>(`/api/luna/memory${qs(sp)}`)
}

export async function createLunaMemory(body: LunaMemoryCreate): Promise<LunaMemory> {
  return api<LunaMemory>('/api/luna/memory', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export async function getLunaMemoryItem(memory_id: string): Promise<LunaMemory> {
  return api<LunaMemory>(`/api/luna/memory/${memory_id}`)
}

export async function updateLunaMemory(memory_id: string, body: LunaMemoryUpdate): Promise<LunaMemory> {
  return api<LunaMemory>(`/api/luna/memory/${memory_id}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

export async function deleteLunaMemory(memory_id: string): Promise<void> {
  return api<void>(`/api/luna/memory/${memory_id}`, { method: 'DELETE' })
}

export async function getLunaMemoryOptOut(): Promise<LunaMemoryOptOut> {
  return api<LunaMemoryOptOut>('/api/luna/memory/opt-out')
}

export async function setLunaMemoryOptOut(memory_enabled: boolean): Promise<LunaMemoryOptOut> {
  return api<LunaMemoryOptOut>('/api/luna/memory/opt-out', {
    method: 'PUT',
    body: JSON.stringify({ memory_enabled }),
  })
}

export async function getLunaProactive(): Promise<LunaProactiveResponse> {
  return api<LunaProactiveResponse>('/api/luna/proactive')
}

export async function dismissLunaProactive(category: string): Promise<void> {
  return api<void>(`/api/luna/proactive/dismiss/${category}`, { method: 'POST' })
}

export async function getLunaProactiveConfig(): Promise<LunaProactiveConfig> {
  return api<LunaProactiveConfig>('/api/luna/proactive/config')
}

export async function setLunaProactiveConfig(body: Partial<LunaProactiveConfig>): Promise<LunaProactiveConfig> {
  return api<LunaProactiveConfig>('/api/luna/proactive/config', {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

export async function listLunaTools(): Promise<LunaToolSpec[]> {
  const data = await api<{ tools: LunaToolSpec[] }>('/api/luna/tools')
  return data.tools
}

export async function executeLunaTool(
  name: string,
  args: Record<string, unknown>,
  confirm_token?: string,
): Promise<LunaToolResult> {
  return api<LunaToolResult>(`/api/luna/tools/${name}/execute`, {
    method: 'POST',
    body: JSON.stringify({ args, confirm_token }),
  })
}

export function lunaSourceLabel(mode: string | undefined, source: string | undefined): string {
  if (mode === 'mock' || source === 'mock-fixture') return 'Mock fixture'
  if (source === 'wya-openrouter-luna-stylist' || source?.includes('openrouter')) return 'OpenRouter Luna stylist'
  if (source === 'wya-conversation-memory' || source?.includes('conversation-memory')) return 'WYA conversation memory'
  if (mode === 'live' || source === 'wya-luna-router') return 'Live WYA Luna router'
  return 'Unknown source'
}

const qs = (params: URLSearchParams): string => {
  const s = params.toString()
  return s ? `?${s}` : ''
}
