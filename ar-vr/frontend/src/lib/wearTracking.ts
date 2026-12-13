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

export interface WardrobeItemInsightInput {
  item_id: string
  name?: string
  wear_count?: number
  sustainability_score?: number
}

export interface WardrobeInsights {
  total: number
  /** Garments worn at least once (server count + local equips). */
  worn: number
  /** Garments never worn yet — the ones sustainability favours rewearing. */
  unworn: number
  /** Mean sustainability over scored garments, or null when none are scored. */
  averageSustainability: number | null
  mostWorn: { itemId: string; label: string; count: number } | null
  totalWears: number
}

/** Wardrobe-level insight: how much is worn, how sustainable, what is loved. */
export function summariseWardrobe(
  items: readonly WardrobeItemInsightInput[],
  log: WearLog,
): WardrobeInsights {
  let worn = 0
  let totalWears = 0
  let sustainabilitySum = 0
  let sustainabilityCount = 0
  let mostWorn: WardrobeInsights['mostWorn'] = null
  for (const item of items) {
    const count = (typeof item.wear_count === 'number' && Number.isFinite(item.wear_count) ? item.wear_count : 0)
      + wearCount(log, item.item_id)
    totalWears += count
    if (count > 0) worn += 1
    if (typeof item.sustainability_score === 'number' && Number.isFinite(item.sustainability_score)) {
      sustainabilitySum += item.sustainability_score
      sustainabilityCount += 1
    }
    if (count > 0 && (!mostWorn || count > mostWorn.count)) {
      mostWorn = { itemId: item.item_id, label: item.name?.trim() || item.item_id, count }
    }
  }
  return {
    total: items.length,
    worn,
    unworn: items.length - worn,
    averageSustainability: sustainabilityCount ? Math.round((sustainabilitySum / sustainabilityCount) * 10) / 10 : null,
    mostWorn,
    totalWears,
  }
}
