export interface RoomHarmonySummary {
  room_id: string
  room_function: string
  score: number
  tier: number
  tier_label: string
  suite_name?: string | null
  breakdown?: Record<string, number>
}

export interface WorldHarmonyState {
  rooms: RoomHarmonySummary[]
  home_harmony_avg: number
}

export const HARMONY_TIER_META: Record<number, { label: string; color: string; hint: string }> = {
  0: { label: 'Unstyled', color: '#64748b', hint: 'Assign a room function and add lighting or decor.' },
  1: { label: 'Cozy', color: '#38bdf8', hint: 'Add matching stations and a lamp to reach Harmonious.' },
  2: { label: 'Harmonious', color: '#a78bfa', hint: 'Combine signature items for a Signature Suite.' },
  3: { label: 'Signature Suite', color: '#34d399', hint: 'Maximum room harmony achieved.' },
}

export function harmonyBadge(tier: number): { label: string; color: string; hint: string } {
  return HARMONY_TIER_META[tier] ?? HARMONY_TIER_META[0]
}

export function harmonyForRoom(
  state: WorldHarmonyState | null | undefined,
  roomId: string | null | undefined,
): RoomHarmonySummary | null {
  if (!state || !roomId) return null
  return state.rooms.find(room => room.room_id === roomId) ?? null
}
