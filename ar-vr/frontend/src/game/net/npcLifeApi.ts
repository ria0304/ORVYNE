/**
 * Frontend client for the NPC 2.0 world-scoped life simulation endpoints.
 *
 * The server stays authoritative: these wrappers only build requests and
 * type the responses. The exported helpers are pure so the presentation
 * rules (never claiming a rumour as first-hand, ETA, labels) stay testable
 * without a renderer or a network.
 */
import { api } from '../../lib/api'
import type { NpcDeepStateSummary } from './npcDepthApi'

export type NpcMemorySource = 'witnessed' | 'told' | 'rumour' | 'inferred'

export interface NpcMemory {
  id: string
  kind: string
  content: string
  importance: number
  source: NpcMemorySource
  day: number
  subject?: string
  experienced?: boolean
}

export interface NpcDecisionCandidate {
  activity: string
  place: string
  score: number
  reasons: string[]
}

export interface NpcDecision {
  activity: string
  place: string
  score: number
  changed: boolean
  committed: boolean
  reason: string
  at: number
  candidates: NpcDecisionCandidate[]
}

export interface NpcExpression {
  felt: string
  intensity: number
  shown: string
  hidden: boolean
}

export interface NpcLifeState {
  npc_id: string
  name: string
  archetype: string
  version: number
  personality: Record<string, number>
  needs: Record<string, number>
  emotions: Record<string, number>
  mood: number
  dominant_emotion: string
  expression: NpcExpression
  current_activity: string
  current_place: string
  routine_now: { activity: string; place: string; day_kind: string }
  last_decision: NpcDecision
  simulated_until: number
  memory_count: number
  top_memories: NpcMemory[]
}

export interface NpcJourney {
  started?: boolean
  reason?: string
  destination?: string
  mode?: string
  minutes?: number
  elapsed?: number
}

export interface NpcConversationTurn {
  speaker: string
  kind: string
  text: string
  topic?: string
}

export interface NpcConversation {
  started: boolean
  reason?: string
  kind?: string
  topic?: string
  turns: NpcConversationTurn[]
}

export interface NpcPresentationSummary {
  place: string
  activity: string
  mood: number
  expression: string
  decisionReason: string
}

const BASE = '/api/npc-life'

export interface NpcSocialBond {
  npc_id: string
  name: string
  kind: string
  trust: number
  affection: number
  respect: number
  interactions: number
  milestones: Array<{ kind: string; day: number; event?: string }>
  deep_state?: NpcDeepStateSummary
}

/** One bounded read for the Lane friends panel (relationship + milestones). */
export async function loadNpcSocialBonds(npcIds: string[]): Promise<NpcSocialBond[]> {
  const params = new URLSearchParams({ npc_ids: npcIds.join(',') })
  const response = await api<{ bonds?: NpcSocialBond[] }>(`${BASE}/social-bonds?${params.toString()}`)
  return response.bonds ?? []
}

export interface NpcBusinessRow {
  npc_id: string
  npc_name: string
  archetype: string
  business_name: string
  kind: string
  reputation: number
  stock: number
  patronage_total: number
  patron_count: number
  orv_wallet_credits: number
  current_place: string
}

export interface NpcPatronageOutcome {
  patronized: boolean
  replayed: boolean
  amount: number
  npc_id: string
  business: { name: string; kind: string; reputation: number; patronage_total: number }
  npc_wallet_credits: number
  relationship?: string | null
}

/** NPC-owned businesses players can support with ORV patronage. */
export async function npcBusinesses(query = '', limit = 50): Promise<NpcBusinessRow[]> {
  const params = new URLSearchParams({ query, limit: String(limit) })
  const response = await api<{ businesses?: NpcBusinessRow[] }>(`${BASE}/businesses?${params.toString()}`)
  return response.businesses ?? []
}

/** Spend ORV at one NPC business; the ledger key makes retries replay-safe. */
export async function patronizeNpcBusiness(
  npcId: string,
  amount: number,
  idempotencyKey?: string,
): Promise<NpcPatronageOutcome> {
  const key = idempotencyKey || (typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `patronage-${Date.now()}-${Math.random().toString(36).slice(2)}`)
  const response = await api<{ outcome: NpcPatronageOutcome }>(
    `${BASE}/${encodeURIComponent(npcId)}/business/patronize`,
    { method: 'POST', body: JSON.stringify({ amount, idempotency_key: key }) },
  )
  return response.outcome
}

export async function npcLifeState(npcId: string): Promise<{ success: boolean; npc: NpcLifeState }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}`)
}

export async function npcLifeSimulate(
  npcId: string,
  body: { day?: number; hour?: number; weather?: string; nearby?: string[] } = {},
): Promise<{ success: boolean; outcome: Record<string, unknown>; npc: NpcLifeState }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/simulate`, { method: 'POST', body: JSON.stringify(body) })
}

export async function npcLifeDecide(
  npcId: string,
  body: { day?: number; hour?: number; weather?: string; nearby?: string[] } = {},
): Promise<{ success: boolean; decision: NpcDecision }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/decide`, { method: 'POST', body: JSON.stringify(body) })
}

export async function npcLifeInteract(
  npcId: string,
  body: { kind?: string; note?: string; gift?: string; day?: number; hour?: number } = {},
): Promise<{ success: boolean; npc: NpcLifeState; relationship: Record<string, unknown> }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/interact`, { method: 'POST', body: JSON.stringify(body) })
}

export async function npcLifeMemories(
  npcId: string,
  context = '',
  limit = 5,
): Promise<{ success: boolean; memories: Array<NpcMemory & { spoken: string; score: number }> }> {
  const params = new URLSearchParams({ context, limit: String(limit) })
  return api(`${BASE}/${encodeURIComponent(npcId)}/memories?${params.toString()}`)
}

export async function npcLifeStory(
  npcId: string,
): Promise<{ success: boolean; story: Record<string, unknown> }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/story`)
}

export async function npcLifeConverse(
  npcId: string,
  body: { other_npc_id: string; day?: number; hour?: number; weather?: string; place?: string; max_turns?: number },
): Promise<{ success: boolean; conversation: NpcConversation }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/converse`, { method: 'POST', body: JSON.stringify(body) })
}

export async function npcLifeJourney(
  npcId: string,
  body: { destination: string; mode?: string; weather?: string; avoid?: string[]; advance_hours?: number; day?: number; hour?: number },
): Promise<{ success: boolean; journey: NpcJourney; world: Record<string, unknown> }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/journey`, { method: 'POST', body: JSON.stringify(body) })
}

export async function npcLifeDebug(npcId: string): Promise<{ success: boolean; inspection: Record<string, unknown> }> {
  return api(`${BASE}/${encodeURIComponent(npcId)}/debug`)
}

// ── Pure presentation helpers ────────────────────────────────────────

function lowerFirst(value: string): string {
  return value ? value.charAt(0).toLowerCase() + value.slice(1) : value
}

/**
 * First-person phrasing for a memory that never overclaims its source:
 * only a witnessed memory is stated as lived experience.
 */
export function memoryLine(memory: NpcMemory): string {
  const content = (memory.content ?? '').trim()
  if (!content) return ''
  switch (memory.source) {
    case 'told':
      return `Someone told me ${lowerFirst(content)}`
    case 'rumour':
      return `I heard a rumour that ${lowerFirst(content)}`
    case 'inferred':
      return `I gathered that ${lowerFirst(content)}`
    default:
      return content
  }
}

export function activityLabel(activity: string): string {
  if (!activity) return 'Idle'
  const words = activity.replace(/_/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function journeyEta(journey: NpcJourney | null | undefined): number | null {
  if (!journey || typeof journey.minutes !== 'number') return null
  const elapsed = typeof journey.elapsed === 'number' ? journey.elapsed : 0
  return Math.max(0, Math.round(journey.minutes - elapsed))
}

export function presentationSummary(npc: NpcLifeState): NpcPresentationSummary {
  return {
    place: npc.current_place,
    activity: activityLabel(npc.current_activity),
    mood: npc.mood,
    expression: npc.expression?.shown ?? 'composed',
    decisionReason: npc.last_decision?.reason ?? '',
  }
}
