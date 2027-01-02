import { api } from '../../lib/api'
import type { EchoAnchor, EchoInspect, EchoKeyframe, EchoView } from '../world/echoes'

export interface EchoSettings {
  enabled: boolean
  home_enabled: boolean
  reduced_motion: boolean
  explanation: string
}

export interface EchoTrends {
  day_index: number
  districts: Record<string, {
    palette: { family: string; count: number }[]
    silhouette: string
    categories: { slot: string; count: number }[]
    jewellery_share: number
    trending_items: { item_id: string; count: number }[]
    mood: string
    sample_size: number
  }>
  lane_mood: string
  most_active_district: string
  source: string
}

export async function loadEchoAnchors(): Promise<EchoAnchor[]> {
  const response = await api<{ anchors?: EchoAnchor[] }>('/api/echoes/anchors')
  return Array.isArray(response?.anchors) ? response.anchors : []
}

export async function listEchoes(params: { anchorId?: string; district?: string; limit?: number } = {}): Promise<EchoView[]> {
  const search = new URLSearchParams()
  if (params.anchorId) search.set('anchor_id', params.anchorId)
  if (params.district) search.set('district', params.district)
  if (params.limit) search.set('limit', String(params.limit))
  const query = search.toString() ? `?${search.toString()}` : ''
  const response = await api<{ echoes?: EchoView[] }>(`/api/echoes${query}`)
  return Array.isArray(response?.echoes) ? response.echoes : []
}

export async function captureEcho(input: {
  anchorId: string
  activityId: string
  keyframes: EchoKeyframe[]
}): Promise<{ echo: EchoView; deduplicated: boolean }> {
  return api('/api/echoes/capture', {
    method: 'POST',
    body: JSON.stringify({
      anchor_id: input.anchorId,
      activity_id: input.activityId,
      pose_keyframes: input.keyframes,
    }),
  })
}

export async function inspectEcho(echoId: string): Promise<EchoInspect> {
  return api(`/api/echoes/${encodeURIComponent(echoId)}/inspect`, { method: 'POST' })
}

export async function saveEchoToInspiration(echoId: string, saved = true): Promise<{ saved_to_inspiration: boolean }> {
  return api(`/api/echoes/${encodeURIComponent(echoId)}/save`, {
    method: 'POST',
    body: JSON.stringify({ saved }),
  })
}

export async function forgetMyEchoes(): Promise<{ forgotten: number }> {
  return api('/api/echoes/forget', { method: 'POST' })
}

export async function loadEchoSettings(): Promise<EchoSettings> {
  return api('/api/echoes/settings')
}

export async function updateEchoSettings(patch: Partial<Pick<EchoSettings, 'enabled' | 'home_enabled' | 'reduced_motion'>>): Promise<EchoSettings> {
  return api('/api/echoes/settings', { method: 'PUT', body: JSON.stringify(patch) })
}

export async function loadEchoTrends(): Promise<EchoTrends> {
  return api('/api/echoes/trends')
}

export async function reportEcho(echoId: string, reason = 'inappropriate'): Promise<{ reported: boolean }> {
  return api(`/api/echoes/${encodeURIComponent(echoId)}/report`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}

export async function loadEchoInspirations(): Promise<{ count: number; entries: Array<{ echo_id: string; anchor_id: string | null; district: string | null; activity_id: string | null; age_label: string }> }> {
  return api('/api/echoes/inspirations')
}
