/** Shared rules for player support of NPC-owned businesses. */

export const MAX_PATRONAGE_CREDITS = 500

export function parsePatronageAmount(raw: string): number | null {
  const value = Math.trunc(Number(raw))
  if (!Number.isFinite(value) || value < 1 || value > MAX_PATRONAGE_CREDITS) return null
  return value
}

export function npcBusinessSubtitle(row: {
  npc_name?: string
  kind?: string
  reputation?: number
  stock?: number
}): string {
  const reputation = Math.max(0, Math.min(1, Number(row.reputation ?? 0)))
  return `${row.npc_name ?? 'Neighbour'} · ${row.kind ?? 'shop'} · reputation ${(reputation * 100).toFixed(0)}% · ${Math.max(0, Math.trunc(Number(row.stock ?? 0)))} in stock`
}
