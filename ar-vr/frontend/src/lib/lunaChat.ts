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
  fixture_id?: string | null
  warnings?: string[]
}

export async function getLunaCapabilities(): Promise<LunaCapabilities> {
  return api<LunaCapabilities>('/api/luna/capabilities')
}

export async function askLuna(message: string, intent?: string): Promise<LunaChatResponse> {
  return api<LunaChatResponse>('/api/luna/chat', {
    method: 'POST',
    body: JSON.stringify(intent ? { message, intent } : { message }),
  })
}

export function lunaSourceLabel(mode: string | undefined, source: string | undefined): string {
  if (mode === 'mock' || source === 'mock-fixture') return 'Mock fixture'
  if (mode === 'live' || source === 'wya-luna-router') return 'Live WYA Luna router'
  return 'Unknown source'
}
