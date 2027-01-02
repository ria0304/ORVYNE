import { api, apiBlob } from '../../lib/api'
import type { LookItem, Rating, RewardResult } from '../state/types'

export interface InvitationState {
  id: string
  title: string
  season: string
  venue_id: string
  venue_label: string
  dress_code: string
  theme_tags: string[]
  host: string
  finale?: boolean
  status: string
  score: Rating | null
  window_open: boolean
}

export async function listInvitations(dayIndex: number): Promise<InvitationState[]> {
  const response = await api<{ invitations: InvitationState[] }>(
    `/api/game/events/invitations?day_index=${dayIndex}`,
  )
  return response.invitations ?? []
}

export async function respondInvitation(id: string): Promise<unknown> {
  return api(`/api/game/events/invitations/${encodeURIComponent(id)}/respond`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
}

export interface AttendResult {
  success: boolean
  rating: Rating
  rewards: RewardResult & { unlock?: string | null }
  replayed: boolean
}

export async function attendInvitation(id: string, items: LookItem[], dayIndex: number): Promise<AttendResult> {
  return api<AttendResult>(`/api/game/events/invitations/${encodeURIComponent(id)}/attend`, {
    method: 'POST',
    body: JSON.stringify({ items, day_index: dayIndex }),
  })
}

export async function submitRunway(items: LookItem[], rhythmScore: number, dayIndex: number): Promise<AttendResult> {
  return api<AttendResult>('/api/game/events/runway/submit', {
    method: 'POST',
    body: JSON.stringify({ items, rhythm_score: rhythmScore, day_index: dayIndex }),
  })
}

export interface BattleState {
  week_index: number
  theme: string
  you: { look: { items?: LookItem[] } | null; score: Rating | null }
  rival: { npc_id: string; name: string; look: LookItem[]; score: Rating }
  your_vote: string | null
  winner: string | null
}

export async function getBattle(week: number): Promise<BattleState> {
  return api<BattleState>(`/api/game/events/battles/current?week_index=${week}`)
}

export async function submitBattle(items: LookItem[], week: number): Promise<unknown> {
  return api('/api/game/events/battles/submit', {
    method: 'POST',
    body: JSON.stringify({ items, week_index: week }),
  })
}

export async function voteBattle(week: number, choice: 'you' | 'rival'): Promise<unknown> {
  return api('/api/game/events/battles/vote', {
    method: 'POST',
    body: JSON.stringify({ week_index: week, choice }),
  })
}

export interface CaptureSummary {
  capture_id: string
  name: string
  room_id?: string | null
  created_at?: string
  image_url?: string
}

export async function listCaptures(): Promise<CaptureSummary[]> {
  const response = await api<{ captures: CaptureSummary[] }>('/api/captures')
  return response.captures ?? []
}

export async function saveCapture(
  dataUrl: string,
  name: string,
  roomId: string,
  viewpoint: Record<string, unknown>,
): Promise<unknown> {
  return api('/api/captures', {
    method: 'POST',
    body: JSON.stringify({ data_url: dataUrl, name, room_id: roomId, viewpoint }),
  })
}

/** Fetch a capture image as an object URL (auth header required; <img> cannot send it). */
export async function captureObjectUrl(captureId: string): Promise<string> {
  const blob = await apiBlob(`/api/captures/${captureId}/image`)
  return URL.createObjectURL(blob)
}
