/**
 * Local wear tracking for wardrobe garments.
 *
 * WYA owns canonical wardrobe data (including its own wear_count when the
 * service reports it), but equipping a garment on the avatar in ORVYNE is an
 * ORVYNE-side event. This log records those wears per user on this device —
 * count + last-worn — so the wardrobe can show "worn ×N" honestly even when
 * the upstream service does not track avatar equips. It never writes back to
 * WYA and never overrides a server-reported count; the UI adds them.
 */

export interface WearRecord {
  count: number
  lastWornAt: string
}

export type WearLog = Record<string, WearRecord>

const storageKey = (userId: string) => `orvyne.wear.v1.${userId}`

function safeStorage(): Pick<Storage, 'getItem' | 'setItem'> | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage } catch { return null }
}

function normalize(value: unknown): WearLog {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {}
  const log: WearLog = {}
  for (const [itemId, raw] of Object.entries(value as Record<string, unknown>)) {
    if (!itemId || !raw || typeof raw !== 'object') continue
    const record = raw as Record<string, unknown>
    const count = Number(record.count)
    if (!Number.isFinite(count) || count <= 0) continue
    log[itemId] = {
      count: Math.floor(count),
      lastWornAt: typeof record.lastWornAt === 'string' ? record.lastWornAt : '',
    }
  }
  return log
}

export function loadWearLog(userId: string, storage: Pick<Storage, 'getItem'> | null = safeStorage()): WearLog {
  if (!storage || !userId) return {}
  try {
    const raw = storage.getItem(storageKey(userId))
    return raw ? normalize(JSON.parse(raw)) : {}
  } catch {
    return {}
  }
}

export function saveWearLog(userId: string, log: WearLog, storage: Pick<Storage, 'setItem'> | null = safeStorage()): void {
  if (!storage || !userId) return
  try { storage.setItem(storageKey(userId), JSON.stringify(log)) } catch { /* quota/privacy: keep in memory */ }
}

/** Returns a new log with one more wear recorded for the garment. */
export function recordWear(log: WearLog, itemId: string, nowIso: string): WearLog {
  if (!itemId) return log
  const previous = log[itemId]
  return {
    ...log,
    [itemId]: { count: (previous?.count ?? 0) + 1, lastWornAt: nowIso },
  }
}

export function wearCount(log: WearLog, itemId: string | null | undefined): number {
  if (!itemId) return 0
  return log[itemId]?.count ?? 0
}
