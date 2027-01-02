/**
 * Local daily goals — a small progression loop that lives entirely on the
 * device, so the Lane is a game even before (or without) the gateway:
 * three deterministic goals a day, XP/credits on completion, levels persist.
 * Server missions remain authoritative when online; this never writes to
 * the server wallet — it is the player's local streak book.
 */

export type GoalKind = 'walk' | 'drive' | 'photo' | 'style' | 'talk' | 'emote' | 'home' | 'mission'

export interface DailyGoalDef {
  kind: GoalKind
  label: string
  unit: string
  target: number
  xp: number
  credits: number
}

export const GOAL_POOL: DailyGoalDef[] = [
  { kind: 'walk', label: 'Stroll the Lane', unit: 'm walked', target: 150, xp: 20, credits: 10 },
  { kind: 'walk', label: 'Long way home', unit: 'm walked', target: 400, xp: 35, credits: 18 },
  { kind: 'drive', label: 'Take the cruiser out', unit: 'm driven', target: 120, xp: 25, credits: 12 },
  { kind: 'photo', label: 'Capture a memory', unit: 'photos', target: 1, xp: 20, credits: 10 },
  { kind: 'photo', label: 'Photographer’s eye', unit: 'photos', target: 3, xp: 40, credits: 20 },
  { kind: 'style', label: 'Fresh fit', unit: 'look changes', target: 1, xp: 25, credits: 12 },
  { kind: 'talk', label: 'Say hello', unit: 'neighbour chats', target: 1, xp: 20, credits: 10 },
  { kind: 'talk', label: 'Lane regular', unit: 'neighbour chats', target: 3, xp: 35, credits: 18 },
  { kind: 'emote', label: 'Express yourself', unit: 'emotes', target: 2, xp: 15, credits: 8 },
  { kind: 'home', label: 'Home sweet home', unit: 'visits staged', target: 1, xp: 15, credits: 8 },
  { kind: 'mission', label: 'Chapter progress', unit: 'missions advanced', target: 1, xp: 50, credits: 30 },
]

export const LOCAL_GOALS_KEY = 'ory-local-goals-v1'

export interface LocalGoalsState {
  /** YYYY-MM-DD the current goal set belongs to. */
  date: string
  /** goal index (into goalsForDate) -> progress */
  progress: Record<number, number>
  claimed: number[]
  xp: number
  credits: number
  goalsCompleted: number
  daysActive: number
}

export function todayKey(now = new Date()): string {
  const y = now.getFullYear()
  const m = String(now.getMonth() + 1).padStart(2, '0')
  const d = String(now.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

/** Deterministic daily pick: same date -> same 3 goals, on every device. */
export function goalsForDate(date: string): DailyGoalDef[] {
  let seed = 2166136261
  for (let i = 0; i < date.length; i++) {
    seed ^= date.charCodeAt(i)
    seed = Math.imul(seed, 16777619)
  }
  const rand = () => {
    seed = Math.imul(seed ^ (seed >>> 15), 2246822519)
    seed ^= seed >>> 13
    return ((seed >>> 0) % 100000) / 100000
  }
  const picked: DailyGoalDef[] = []
  const used = new Set<string>()
  let guard = 0
  while (picked.length < 3 && guard++ < 100) {
    const def = GOAL_POOL[Math.floor(rand() * GOAL_POOL.length) % GOAL_POOL.length]
    const key = `${def.kind}:${def.target}`
    if (used.has(key)) continue
    used.add(key)
    picked.push(def)
  }
  return picked
}

export function levelForXp(xp: number): number {
  return 1 + Math.floor(Math.sqrt(Math.max(0, xp) / 100))
}

export function titleForLevel(level: number): string {
  if (level >= 10) return 'Lane Legend'
  if (level >= 7) return 'Style Icon'
  if (level >= 5) return 'Regular'
  if (level >= 3) return 'Neighbour'
  if (level >= 2) return 'Newcomer'
  return 'First Steps'
}

export function freshLocalGoals(date = todayKey()): LocalGoalsState {
  return { date, progress: {}, claimed: [], xp: 0, credits: 0, goalsCompleted: 0, daysActive: 1 }
}

/** Roll the state over to a new day (keeping lifetime XP/credits), or restore it. */
export function rollToDate(state: LocalGoalsState | null, date = todayKey()): LocalGoalsState {
  if (!state) return freshLocalGoals(date)
  if (state.date === date) return state
  return {
    ...state,
    date,
    progress: {},
    claimed: [],
    daysActive: state.daysActive + 1,
  }
}

/**
 * Add progress of `kind` towards today's matching goals. Completing a goal
 * claims its reward exactly once. Returns the (possibly same) state.
 */
export function applyProgress(
  state: LocalGoalsState,
  kind: GoalKind,
  amount: number,
  date = todayKey(),
): LocalGoalsState {
  const rolled = rollToDate(state, date)
  if (!(amount > 0)) return rolled
  const goals = goalsForDate(rolled.date)
  let progress = rolled.progress
  let claimed = rolled.claimed
  let xp = rolled.xp
  let credits = rolled.credits
  let goalsCompleted = rolled.goalsCompleted
  goals.forEach((def, index) => {
    if (def.kind !== kind) return
    const next = Math.min(def.target, (progress[index] ?? 0) + amount)
    if (progress[index] === next && claimed.includes(index)) return
    if (progress === rolled.progress) progress = { ...rolled.progress }
    progress[index] = next
    if (next >= def.target && !claimed.includes(index)) {
      claimed = [...claimed, index]
      xp += def.xp
      credits += def.credits
      goalsCompleted += 1
    }
  })
  if (progress === rolled.progress && claimed === rolled.claimed && rolled === state) return state
  return { ...rolled, progress, claimed, xp, credits, goalsCompleted }
}

interface StorageLike {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
}

function defaultStorage(): StorageLike | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

export function sanitiseLocalGoals(raw: unknown, date = todayKey()): LocalGoalsState {
  const fallback = freshLocalGoals(date)
  if (!raw || typeof raw !== 'object') return fallback
  const value = raw as Record<string, unknown>
  const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) && v >= 0 ? Math.floor(v) : 0)
  const progress: Record<number, number> = {}
  if (value.progress && typeof value.progress === 'object') {
    for (const [k, v] of Object.entries(value.progress as Record<string, unknown>)) {
      const index = Number(k)
      if (Number.isInteger(index) && index >= 0 && index < 3) progress[index] = num(v)
    }
  }
  const claimed = Array.isArray(value.claimed)
    ? [...new Set(value.claimed.filter((v): v is number => Number.isInteger(v) && (v as number) >= 0 && (v as number) < 3))]
    : []
  const sameDay = value.date === date
  return {
    date,
    progress: sameDay ? progress : {},
    claimed: sameDay ? claimed : [],
    xp: num(value.xp),
    credits: num(value.credits),
    goalsCompleted: num(value.goalsCompleted),
    daysActive: Math.max(1, num(value.daysActive) || 1),
  }
}

export function loadLocalGoals(storage: StorageLike | null = defaultStorage(), date = todayKey()): LocalGoalsState {
  try {
    const raw = storage?.getItem(LOCAL_GOALS_KEY)
    if (!raw) return freshLocalGoals(date)
    return sanitiseLocalGoals(JSON.parse(raw) as unknown, date)
  } catch {
    return freshLocalGoals(date)
  }
}

export function saveLocalGoals(state: LocalGoalsState, storage: StorageLike | null = defaultStorage()): void {
  try {
    storage?.setItem(LOCAL_GOALS_KEY, JSON.stringify(state))
  } catch {
    /* private mode: goals last for the session only */
  }
}
