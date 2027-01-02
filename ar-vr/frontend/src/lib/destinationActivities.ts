/**
 * ORVYNE destination activities.
 *
 * The destination catalogue advertises experiences ("Swim", "Play an arcade
 * game", "Ride the wheel") but a prop on its own is not an activity. This
 * module turns every advertised activity into a concrete, playable goal with a
 * mechanic, a target, an optional time limit and an XP value.
 *
 * The definitions are derived from `worldDestinations` so a destination can
 * never advertise an activity the venue does not let the player perform. The
 * engine is pure: the venue explorer renders the stations, while these
 * functions decide whether an action counts, when a timed run expires and when
 * the activity is complete. That keeps the rules testable without a renderer.
 */

import { DESTINATIONS, type Destination } from './worldDestinations'

export type ActivityMechanic = 'explore' | 'collect' | 'skill' | 'timed' | 'social' | 'relax'

export interface MechanicSpec {
  label: string
  instruction: string
  goal: number
  timeLimitSeconds: number | null
  xp: number
}

export const ACTIVITY_MECHANICS: Record<ActivityMechanic, MechanicSpec> = {
  explore: {
    label: 'Explore',
    instruction: 'Reach the marker and take a closer look.',
    goal: 1,
    timeLimitSeconds: null,
    xp: 6,
  },
  collect: {
    label: 'Collect',
    instruction: 'Gather each highlighted piece in the venue.',
    goal: 3,
    timeLimitSeconds: null,
    xp: 10,
  },
  skill: {
    label: 'Skill',
    instruction: 'Act when the moving marker crosses the golden zone.',
    goal: 3,
    timeLimitSeconds: 30,
    xp: 14,
  },
  timed: {
    label: 'Challenge',
    instruction: 'Complete every step before the timer runs out.',
    goal: 4,
    timeLimitSeconds: 25,
    xp: 16,
  },
  social: {
    label: 'Social',
    instruction: 'Take part with the people around you.',
    goal: 2,
    timeLimitSeconds: null,
    xp: 10,
  },
  relax: {
    label: 'Unwind',
    instruction: 'Slow down and settle into the space.',
    goal: 1,
    timeLimitSeconds: null,
    xp: 6,
  },
}

export interface DestinationActivity {
  /** Stable id `destinationId:activity-slug`. */
  id: string
  destinationId: string
  /** The advertised activity text from the destination catalogue. */
  label: string
  description: string
  mechanic: ActivityMechanic
  goal: number
  timeLimitSeconds: number | null
  xp: number
  /** Server progression event kind recorded when the activity is completed. */
  progressionEvent: string
}

const RULES: ReadonlyArray<readonly [RegExp, ActivityMechanic]> = [
  [/swim|climb|ride|play|tune|cook|garden|hike|dance|perform|match|booth|wheel/i, 'skill'],
  [/collect|photograph|inspect|read|browse|view|tour|try|compare/i, 'explore'],
  [/taste|gather|pick|shop/i, 'collect'],
  [/meet|attend|host|talk|greet|festival|procession|friends|neighbour|people-watch/i, 'social'],
  [/rest|soak|picnic|sit|relax|watch|sleep/i, 'relax'],
  [/walk|explore|start|trail|ride|ferry/i, 'timed'],
]

export function classifyActivity(label: string): ActivityMechanic {
  for (const [pattern, mechanic] of RULES) {
    if (pattern.test(label)) return mechanic
  }
  return 'explore'
}

function slug(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48)
}

/** Concrete activity definitions for one destination, in catalogue order. */
export function activitiesFor(destination: Destination): DestinationActivity[] {
  const used = new Set<string>()
  return destination.activities.map((label, index) => {
    const mechanic = classifyActivity(label)
    const spec = ACTIVITY_MECHANICS[mechanic]
    const base = slug(label) || `activity-${index + 1}`
    const unique = used.has(base) ? `${base}-${index + 1}` : base
    used.add(unique)
    return {
      id: `${destination.id}:${unique}`,
      destinationId: destination.id,
      label,
      description: `${label} — ${spec.instruction}`,
      mechanic,
      goal: spec.goal,
      timeLimitSeconds: spec.timeLimitSeconds,
      xp: spec.xp,
      progressionEvent: 'destination_activity_completed',
    }
  })
}

const ACTIVITY_INDEX = new Map<string, DestinationActivity[]>(
  DESTINATIONS.map(destination => [destination.id, activitiesFor(destination)]),
)

export function activitiesForDestination(destinationId: string): DestinationActivity[] {
  return [...(ACTIVITY_INDEX.get(destinationId) ?? [])]
}

export function findActivity(activityId: string): DestinationActivity | undefined {
  for (const list of ACTIVITY_INDEX.values()) {
    const match = list.find(activity => activity.id === activityId)
    if (match) return match
  }
  return undefined
}

export function allDestinationActivities(): DestinationActivity[] {
  return [...ACTIVITY_INDEX.values()].flat()
}

/** Deterministic station anchors inside a venue, one per activity. */
export interface StationAnchor { x: number; z: number }

export function activityStationAnchors(
  size: { width: number; depth: number },
  spawn: { x: number; z: number },
  count: number,
): StationAnchor[] {
  const safeCount = Math.max(0, Math.floor(count))
  if (!safeCount) return []
  const radius = Math.max(1.5, Math.min(size.width, size.depth) * 0.24)
  const centerX = Math.max(-size.width / 2 + 1.5, Math.min(size.width / 2 - 1.5, spawn.x))
  const centerZ = Math.max(-size.depth / 2 + 1.5, Math.min(size.depth / 2 - 1.5, spawn.z - radius * 0.4))
  return Array.from({ length: safeCount }, (_, index) => {
    const angle = (Math.PI * 2 * index) / safeCount + Math.PI / 6
    // Keep stations clear of the outer walls.
    const x = Math.max(-size.width / 2 + 1.2, Math.min(size.width / 2 - 1.2, centerX + Math.cos(angle) * radius))
    const z = Math.max(-size.depth / 2 + 1.2, Math.min(size.depth / 2 - 1.2, centerZ + Math.sin(angle) * radius))
    return { x: Number(x.toFixed(3)), z: Number(z.toFixed(3)) }
  })
}

// ── Pure activity engine ─────────────────────────────────────────────────────

/** Where the player can begin an activity from, beyond a dedicated station. */
export type ActivitySource = 'station' | 'npc' | 'seat' | 'interactive'

export interface ActivityContext {
  /** An NPC is within talking distance. */
  nearNpc: boolean
  /** A seat/bench is within reach. */
  nearSeat: boolean
  /** Any interactive venue object is within reach. */
  nearInteractive: boolean
  /** Other people are present in the venue. */
  nearbyVisitors: number
}

export interface ActivityOpportunity {
  activity: DestinationActivity
  source: Exclude<ActivitySource, 'station'>
}

/**
 * Contextual ways to begin an activity without walking to its station.
 *
 * Skill and timed challenges stay tied to their station (you cannot play an
 * arcade cabinet from across the room), but social, relax and explore/collect
 * activities can begin from what they are actually about: the people, the
 * seating or the object the player is standing beside.
 */
export function contextualActivityOpportunities(
  activities: readonly DestinationActivity[],
  context: ActivityContext,
  options: { completed?: readonly string[]; activeId?: string | null } = {},
): ActivityOpportunity[] {
  const completed = new Set(options.completed ?? [])
  const result: ActivityOpportunity[] = []
  for (const activity of activities) {
    if (completed.has(activity.id) || activity.id === options.activeId) continue
    if (activity.mechanic === 'social' && (context.nearNpc || context.nearbyVisitors > 0)) {
      result.push({ activity, source: 'npc' })
    } else if (activity.mechanic === 'relax' && context.nearSeat) {
      result.push({ activity, source: 'seat' })
    } else if ((activity.mechanic === 'explore' || activity.mechanic === 'collect') && context.nearInteractive) {
      result.push({ activity, source: 'interactive' })
    }
  }
  return result
}

export type ActivityStatus = 'active' | 'completed' | 'failed' | 'cancelled'

export interface ActivityState {
  activityId: string
  status: ActivityStatus
  progress: number
  goal: number
  startedAt: number
  deadline: number | null
  attempts: number
  hits: number
  message: string
}

export type ActionQuality = 'hit' | 'miss'

export function beginActivity(activity: DestinationActivity, now = Date.now()): ActivityState {
  return {
    activityId: activity.id,
    status: 'active',
    progress: 0,
    goal: activity.goal,
    startedAt: now,
    deadline: activity.timeLimitSeconds === null ? null : now + activity.timeLimitSeconds * 1000,
    attempts: 0,
    hits: 0,
    message: activity.description,
  }
}

/** Apply one player action. `miss` only rejects `skill` actions. */
export function performActivityAction(
  activity: DestinationActivity,
  state: ActivityState,
  now = Date.now(),
  quality: ActionQuality = 'hit',
): ActivityState {
  if (state.status !== 'active') return state
  const expired = state.deadline !== null && now > state.deadline
  if (expired) {
    return { ...state, status: 'failed', message: 'Time ran out. Try again from the activity station.' }
  }
  const attempts = state.attempts + 1
  if (activity.mechanic === 'skill' && quality === 'miss') {
    return { ...state, attempts, message: 'Missed the timing window — watch the golden zone.' }
  }
  const hits = state.hits + 1
  const progress = Math.min(state.goal, state.progress + 1)
  if (progress >= state.goal) {
    return { ...state, progress, hits, attempts, status: 'completed', message: `Completed: ${activity.label}` }
  }
  const remaining = state.deadline === null ? '' : ` · ${Math.max(0, Math.ceil((state.deadline - now) / 1000))}s left`
  return {
    ...state,
    progress,
    hits,
    attempts,
    message: `${activity.label}: ${progress}/${state.goal}${remaining}`,
  }
}

/** Advance a timed activity's clock. Other mechanics ignore time. */
export function tickActivity(activity: DestinationActivity, state: ActivityState, now = Date.now()): ActivityState {
  if (state.status !== 'active' || state.deadline === null) return state
  if (now > state.deadline) {
    return { ...state, status: 'failed', message: 'Time ran out. Try again from the activity station.' }
  }
  return state
}

export function cancelActivity(state: ActivityState): ActivityState {
  if (state.status !== 'active') return state
  return { ...state, status: 'cancelled', message: 'Activity left' }
}

export function remainingSeconds(state: ActivityState, now = Date.now()): number | null {
  if (state.deadline === null) return null
  return Math.max(0, (state.deadline - now) / 1000)
}

export function activityPercent(state: ActivityState): number {
  if (state.goal <= 0) return 0
  return Math.round((state.progress / state.goal) * 100)
}

export interface ActivityCompletion {
  destinationId: string
  activityId: string
  completedAt: string
}

export interface CompletionStore {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

const STORAGE_KEY = 'orvyne.destination.activities'

function defaultStore(): CompletionStore | null {
  try {
    return typeof window !== 'undefined' ? window.localStorage : null
  } catch {
    return null
  }
}

/** Completion ids grouped by destination, loaded defensively. */
export function loadCompletions(store: CompletionStore | null = defaultStore()): Record<string, string[]> {
  if (!store) return {}
  try {
    const raw = store.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const result: Record<string, string[]> = {}
    for (const [destinationId, value] of Object.entries(parsed)) {
      if (!Array.isArray(value)) continue
      const ids = value.filter((entry): entry is string => typeof entry === 'string')
      if (ids.length) result[destinationId] = [...new Set(ids)]
    }
    return result
  } catch {
    return {}
  }
}

/** Record a completion locally and return the updated map. Idempotent. */
export function recordCompletion(
  destinationId: string,
  activityId: string,
  store: CompletionStore | null = defaultStore(),
): Record<string, string[]> {
  const current = loadCompletions(store)
  const list = current[destinationId] ?? []
  if (!list.includes(activityId)) {
    current[destinationId] = [...list, activityId]
    try {
      store?.setItem(STORAGE_KEY, JSON.stringify(current))
    } catch {
      // A full or disabled storage must not break gameplay.
    }
  }
  return current
}

export function isActivityComplete(completions: Record<string, string[]>, destinationId: string, activityId: string): boolean {
  return (completions[destinationId] ?? []).includes(activityId)
}

/** Fraction of a destination's activities the player has completed. */
export function destinationActivityProgress(
  destinationId: string,
  completions: Record<string, string[]>,
): { completed: number; total: number; percent: number } {
  const total = activitiesForDestination(destinationId).length
  const done = (completions[destinationId] ?? []).filter(id => activitiesForDestination(destinationId).some(a => a.id === id)).length
  return { completed: done, total, percent: total ? Math.round((done / total) * 100) : 0 }
}
