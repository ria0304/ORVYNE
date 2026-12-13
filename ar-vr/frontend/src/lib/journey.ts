/**
 * The ORVYNE journey: Home → Style → Shop → Discover → Drive → Belong.
 *
 * A stage is completed by something the signed-in user actually did in the world, never by a timer or a click on
 * the tracker itself. Completion is stored in this browser, scoped to the ORVYNE user id, so it survives reloads
 * on this device but is not synced across devices.
 */
export type JourneyStageId = 'home' | 'style' | 'shop' | 'discover' | 'drive' | 'belong'

export interface JourneyStage {
  id: JourneyStageId
  label: string
  icon: string
  /** What completes it, shown as the tooltip. */
  hint: string
}

export const JOURNEY_STAGES: readonly JourneyStage[] = [
  { id: 'home', label: 'Home', icon: '🏠', hint: 'Walk around your home' },
  { id: 'style', label: 'Style', icon: '👕', hint: 'Open your wardrobe or a fitting room' },
  { id: 'shop', label: 'Shop', icon: '🛍️', hint: 'Step inside the Orvyne Galleria' },
  { id: 'discover', label: 'Discover', icon: '💎', hint: 'Visit VELARIS or another district venue' },
  { id: 'drive', label: 'Drive', icon: '🚗', hint: 'Ride your cruiser' },
  { id: 'belong', label: 'Belong', icon: '💜', hint: 'Talk to someone in your neighbourhood' },
]

export type JourneyEvent =
  | { type: 'home-walked' }
  | { type: 'station-opened'; station: string }
  | { type: 'mall-entered' }
  | { type: 'venue-visited'; venueId: string }
  | { type: 'cruiser-ridden' }
  | { type: 'npc-talked' }

export type JourneyState = Record<JourneyStageId, boolean>

export const emptyJourney = (): JourneyState => ({ home: false, style: false, shop: false, discover: false, drive: false, belong: false })

const STYLE_STATIONS = new Set(['wardrobe', 'fitting-room'])
const DISCOVER_STATIONS = new Set(['display case'])
const DISCOVER_VENUES = new Set(['velaris-atelier', 'mall-velaris', 'artisan-plaza'])

/** The stage a world event completes, or null when it completes none. */
export function stageForEvent(event: JourneyEvent): JourneyStageId | null {
  switch (event.type) {
    case 'home-walked': return 'home'
    case 'station-opened':
      if (STYLE_STATIONS.has(event.station)) return 'style'
      if (DISCOVER_STATIONS.has(event.station)) return 'discover'
      return null
    case 'mall-entered': return 'shop'
    case 'venue-visited': return DISCOVER_VENUES.has(event.venueId) ? 'discover' : null
    case 'cruiser-ridden': return 'drive'
    case 'npc-talked': return 'belong'
  }
}

/** Pure reducer. Returns the same object when nothing changes so React can skip a render. */
export function applyJourneyEvent(state: JourneyState, event: JourneyEvent): JourneyState {
  const stage = stageForEvent(event)
  if (!stage || state[stage]) return state
  return { ...state, [stage]: true }
}

export function journeyProgress(state: JourneyState): { done: number; total: number; next: JourneyStage | null } {
  const done = JOURNEY_STAGES.filter(s => state[s.id]).length
  return { done, total: JOURNEY_STAGES.length, next: JOURNEY_STAGES.find(s => !state[s.id]) ?? null }
}

const storageKey = (userId: string) => `orvyne.journey.v1.${userId}`

export function loadJourney(userId: string, storage: Pick<Storage, 'getItem'> | null = safeStorage()): JourneyState {
  const base = emptyJourney()
  if (!storage || !userId) return base
  try {
    const raw = storage.getItem(storageKey(userId))
    if (!raw) return base
    const parsed: unknown = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return base
    for (const stage of JOURNEY_STAGES) base[stage.id] = (parsed as Record<string, unknown>)[stage.id] === true
  } catch { /* corrupt or blocked storage: start fresh */ }
  return base
}

/**
 * Merge the server-authoritative journey (`GET /api/world/journey`, fed by
 * world-runtime events on any device) into this device's local record.
 * Union only: a stage either source has earned stays earned — both sides
 * are written exclusively by real deeds, so neither can inflate the other.
 * Returns the same object when the server adds nothing.
 */
export function mergeServerJourney(state: JourneyState, payload: unknown): JourneyState {
  if (!payload || typeof payload !== 'object') return state
  const stages = (payload as { stages?: unknown }).stages
  if (!Array.isArray(stages)) return state
  const known = new Set(JOURNEY_STAGES.map(stage => stage.id))
  let next: JourneyState | null = null
  for (const entry of stages) {
    if (!entry || typeof entry !== 'object') continue
    const record = entry as { id?: unknown; completed?: unknown }
    if (typeof record.id !== 'string' || !known.has(record.id as JourneyStageId)) continue
    const id = record.id as JourneyStageId
    if (record.completed === true && !state[id]) {
      next ??= { ...state }
      next[id] = true
    }
  }
  return next ?? state
}

export function saveJourney(userId: string, state: JourneyState, storage: Pick<Storage, 'setItem'> | null = safeStorage()): void {
  if (!storage || !userId) return
  try { storage.setItem(storageKey(userId), JSON.stringify(state)) } catch { /* quota or privacy mode: progress stays in memory */ }
}

function safeStorage(): Storage | null {
  try { return typeof localStorage === 'undefined' ? null : localStorage } catch { return null }
}
