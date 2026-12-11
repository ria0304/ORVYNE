/** ORVYNE Memories: shared types and pure helpers for the personal timeline. */

export type MemorySource = 'activity' | 'capture' | 'purchase' | 'pet' | 'reminder' | 'achievement'

export interface MemoryEntry {
  memoryId: string
  source: MemorySource
  title: string
  at: string
  detail: Record<string, unknown>
  ref: Record<string, unknown>
}

export interface MemorySnapshot {
  source: MemorySource
  title: string
  at: string
  detail: Record<string, unknown>
}

export interface MemoryFavourite {
  memoryId: string
  snapshot: MemorySnapshot
  createdAt: string | null
}

export const MEMORY_SOURCES: Array<{ key: MemorySource; label: string; icon: string }> = [
  { key: 'activity', label: 'Activity', icon: '✦' },
  { key: 'capture', label: 'Photos', icon: '📷' },
  { key: 'purchase', label: 'Shopping', icon: '🛍️' },
  { key: 'pet', label: 'Pets', icon: '🐾' },
  { key: 'reminder', label: 'Reminders', icon: '⏰' },
  { key: 'achievement', label: 'Achievements', icon: '🏅' },
]

const SOURCE_KEYS = new Set<string>(MEMORY_SOURCES.map(source => source.key))

const asRecord = (value: unknown): Record<string, unknown> =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}

export function normalizeMemory(raw: unknown): MemoryEntry | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const memoryId = typeof value.memory_id === 'string' ? value.memory_id.trim() : ''
  const source = typeof value.source === 'string' ? value.source : ''
  const title = typeof value.title === 'string' ? value.title.trim() : ''
  if (!memoryId || !title || !SOURCE_KEYS.has(source)) return null
  const at = typeof value.at === 'string' && !Number.isNaN(new Date(value.at).getTime()) ? value.at : ''
  return {
    memoryId,
    source: source as MemorySource,
    title: title.slice(0, 200),
    at,
    detail: asRecord(value.detail),
    ref: asRecord(value.ref),
  }
}

export function normalizeMemories(raw: unknown): MemoryEntry[] {
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  const entries: MemoryEntry[] = []
  for (const item of raw) {
    const entry = normalizeMemory(item)
    if (!entry || seen.has(entry.memoryId)) continue
    seen.add(entry.memoryId)
    entries.push(entry)
  }
  return entries
}

export function normalizeFavourite(raw: unknown): MemoryFavourite | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const memoryId = typeof value.memory_id === 'string' ? value.memory_id.trim() : ''
  const snapshot = asRecord(value.snapshot)
  const source = typeof snapshot.source === 'string' ? snapshot.source : ''
  const title = typeof snapshot.title === 'string' ? snapshot.title.trim() : ''
  if (!memoryId || !title || !SOURCE_KEYS.has(source)) return null
  return {
    memoryId,
    snapshot: {
      source: source as MemorySource,
      title,
      at: typeof snapshot.at === 'string' ? snapshot.at : '',
      detail: asRecord(snapshot.detail),
    },
    createdAt: typeof value.created_at === 'string' ? value.created_at : null,
  }
}

export function normalizeFavourites(raw: unknown): MemoryFavourite[] {
  if (!Array.isArray(raw)) return []
  return raw.map(normalizeFavourite).filter((item): item is MemoryFavourite => !!item)
}

export function snapshotFor(entry: MemoryEntry): MemorySnapshot {
  return { source: entry.source, title: entry.title, at: entry.at, detail: entry.detail }
}

export function sourceLabel(source: MemorySource): string {
  return MEMORY_SOURCES.find(item => item.key === source)?.label ?? source
}

export function filterMemories(entries: readonly MemoryEntry[], activeSources: readonly MemorySource[]): MemoryEntry[] {
  if (!activeSources.length) return [...entries]
  const wanted = new Set(activeSources)
  return entries.filter(entry => wanted.has(entry.source))
}

export interface MemoryDay {
  day: string
  label: string
  entries: MemoryEntry[]
}

/** Group a newest-first list into calendar days, preserving order. */
export function groupByDay(entries: readonly MemoryEntry[], now: Date = new Date()): MemoryDay[] {
  const days: MemoryDay[] = []
  const index = new Map<string, MemoryDay>()
  for (const entry of entries) {
    const date = entry.at ? new Date(entry.at) : null
    const day = date && !Number.isNaN(date.getTime()) ? date.toISOString().slice(0, 10) : 'unknown'
    let group = index.get(day)
    if (!group) {
      group = { day, label: dayLabel(date, now), entries: [] }
      index.set(day, group)
      days.push(group)
    }
    group.entries.push(entry)
  }
  return days
}

export function dayLabel(date: Date | null, now: Date = new Date()): string {
  if (!date || Number.isNaN(date.getTime())) return 'Undated'
  const startOf = (value: Date) => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime()
  const diffDays = Math.round((startOf(now) - startOf(date)) / 86_400_000)
  if (diffDays === 0) return 'Today'
  if (diffDays === 1) return 'Yesterday'
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric' })
}

export function formatMemoryTime(at: string): string {
  const date = at ? new Date(at) : null
  if (!date || Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}
