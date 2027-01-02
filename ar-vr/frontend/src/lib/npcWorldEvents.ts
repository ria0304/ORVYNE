/**
 * Bounded, local record of meaningful world moments the next neighbour
 * conversation can carry to the gateway. Events are de-duplicated per day and
 * capped so a long session never grows without limit; the gateway remains the
 * durable owner of what each NPC actually remembers.
 */

export interface NpcWorldEvent {
  kind: string
  label: string
  day?: number | null
  location?: string
}

const STORAGE_KEY = 'orvyne.npc.world-events'
const MAX_EVENTS = 8

let memory: NpcWorldEvent[] = []

function storage(): Storage | null {
  try {
    return typeof globalThis.localStorage === 'undefined' ? null : globalThis.localStorage
  } catch {
    return null
  }
}

function sanitise(raw: unknown): NpcWorldEvent | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const label = typeof value.label === 'string' ? value.label.trim().slice(0, 200) : ''
  if (!label) return null
  return {
    kind: typeof value.kind === 'string' && value.kind.trim() ? value.kind.trim().slice(0, 40) : 'moment',
    label,
    day: typeof value.day === 'number' && Number.isFinite(value.day) ? Math.max(0, Math.floor(value.day)) : null,
    location: typeof value.location === 'string' ? value.location.trim().slice(0, 120) : '',
  }
}

function load(): NpcWorldEvent[] {
  if (memory.length) return memory
  const store = storage()
  if (!store) return memory
  try {
    const parsed = JSON.parse(store.getItem(STORAGE_KEY) ?? '[]')
    memory = Array.isArray(parsed) ? parsed.map(sanitise).filter((event): event is NpcWorldEvent => Boolean(event)).slice(-MAX_EVENTS) : []
  } catch {
    memory = []
  }
  return memory
}

function persist(events: NpcWorldEvent[]): void {
  memory = events.slice(-MAX_EVENTS)
  const store = storage()
  if (!store) return
  try { store.setItem(STORAGE_KEY, JSON.stringify(memory)) } catch { /* private mode */ }
}

/** Record one moment; exact duplicates for the same day are ignored. */
export function recordNpcWorldEvent(event: NpcWorldEvent): void {
  const cleaned = sanitise(event)
  if (!cleaned) return
  const existing = load()
  const day = cleaned.day ?? null
  if (existing.some(entry => entry.kind === cleaned.kind && entry.label.toLowerCase() === cleaned.label.toLowerCase() && (entry.day ?? null) === day)) {
    return
  }
  persist([...existing, cleaned])
}

export function recentNpcWorldEvents(limit = MAX_EVENTS): NpcWorldEvent[] {
  const events = load()
  return events.slice(-Math.max(1, Math.min(MAX_EVENTS, limit)))
}

export function clearNpcWorldEvents(): void {
  memory = []
  const store = storage()
  try { store?.removeItem(STORAGE_KEY) } catch { /* ignore */ }
}
