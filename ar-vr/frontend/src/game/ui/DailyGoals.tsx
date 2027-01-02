import { useEffect, useRef, useState } from 'react'
import {
  applyProgress, goalsForDate, levelForXp, loadLocalGoals, saveLocalGoals,
  titleForLevel, todayKey, type GoalKind, type LocalGoalsState,
} from '../localGoals'

export interface GoalInputs {
  /** Player position (world metres); distance deltas feed walk/drive goals. */
  x: number
  z: number
  driving: boolean
  /** Current look id; a change counts as a style goal. */
  lookId: string | null
  /** Lifetime capture count; increases count as photos. */
  captures: number
  /** Completed-mission count from the server state; increases count. */
  missionsDone: number
  /** True while standing inside the player's home bounds. */
  insideHome: boolean
  /** Nonce bumped by the shell on emote use / NPC talk (see OrvyneGame). */
  emoteNonce: number
  talkNonce: number
}

const dist = (ax: number, az: number, bx: number, bz: number) => Math.hypot(ax - bx, az - bz)

/**
 * Accumulate fractional per-frame movement into whole metres. At 60fps a
 * frame moves ~0.07m, so emitting `Math.round(moved)` per frame would round
 * every step to zero and walk/drive goals could never progress.
 */
export function accumulateMetres(accumulator: number, moved: number): { whole: number; accumulator: number } {
  const total = Math.max(0, accumulator) + Math.max(0, moved)
  const whole = Math.floor(total)
  return { whole, accumulator: total - whole }
}

/**
 * Bridges live play into the local daily-goals book. Pure accumulation from
 * position/count deltas — works online and as a guest, and persists locally.
 */
export function useLocalGoals(inputs: GoalInputs): LocalGoalsState {
  const [state, setState] = useState<LocalGoalsState>(() => loadLocalGoals())
  const prev = useRef<{ x: number; z: number; lookId: string | null; captures: number; missionsDone: number; home: boolean; emote: number; talk: number; walkAcc: number; driveAcc: number } | null>(null)

  useEffect(() => {
    const p = prev.current
    prev.current = {
      x: inputs.x, z: inputs.z, lookId: inputs.lookId, captures: inputs.captures,
      missionsDone: inputs.missionsDone, home: inputs.insideHome, emote: inputs.emoteNonce, talk: inputs.talkNonce,
      walkAcc: p?.walkAcc ?? 0, driveAcc: p?.driveAcc ?? 0,
    }
    const events: [GoalKind, number][] = []
    if (!p) {
      // First frame: spawning inside your home counts as arriving home.
      if (inputs.insideHome) events.push(['home', 1])
    } else {
      const moved = dist(p.x, p.z, inputs.x, inputs.z)
      // Ignore teleports/respawns: achievable walking is well under this per frame.
      if (moved > 0 && moved < 5) {
        if (inputs.driving) {
          const next = accumulateMetres(prev.current.driveAcc, moved)
          prev.current.driveAcc = next.accumulator
          if (next.whole > 0) events.push(['drive', next.whole])
        } else {
          const next = accumulateMetres(prev.current.walkAcc, moved)
          prev.current.walkAcc = next.accumulator
          if (next.whole > 0) events.push(['walk', next.whole])
        }
      }
      if (inputs.lookId && p.lookId && inputs.lookId !== p.lookId) events.push(['style', 1])
      if (inputs.captures > p.captures) events.push(['photo', inputs.captures - p.captures])
      if (inputs.missionsDone > p.missionsDone) events.push(['mission', inputs.missionsDone - p.missionsDone])
      if (inputs.insideHome && !p.home) events.push(['home', 1])
      if (inputs.emoteNonce > p.emote) events.push(['emote', inputs.emoteNonce - p.emote])
      if (inputs.talkNonce > p.talk) events.push(['talk', inputs.talkNonce - p.talk])
    }
    if (!events.length) return
    setState(current => {
      let next = current
      for (const [kind, amount] of events) next = applyProgress(next, kind, amount, todayKey())
      if (next !== current) saveLocalGoals(next)
      return next
    })
  }, [inputs])

  return state
}

export function DailyGoalsCard({ state }: { state: LocalGoalsState }) {
  const [open, setOpen] = useState(false)
  const goals = goalsForDate(state.date)
  const level = levelForXp(state.xp)
  if (state.date !== todayKey()) return null
  return (
    <div className="ory-goals" role="status" aria-label="Daily goals">
      <button type="button" className="ory-goals-head" onClick={() => setOpen(value => !value)} aria-expanded={open}>
        <span>★ Lv {level} · {titleForLevel(level)}</span>
        <span>{state.claimed.length}/{goals.length} goals · {state.credits} local ORV</span>
        <span aria-hidden>{open ? '▾' : '▸'}</span>
      </button>
      {open && (
        <ul className="ory-goals-list">
          {goals.map((goal, index) => {
            const done = state.claimed.includes(index)
            const progress = Math.min(goal.target, state.progress[index] ?? 0)
            return (
              <li key={`${goal.kind}-${goal.target}-${index}`} className={done ? 'is-done' : ''}>
                <span>{done ? '✓' : '○'} {goal.label}</span>
                <small>{progress}/{goal.target} {goal.unit} · +{goal.xp} XP</small>
              </li>
            )
          })}
          <li className="ory-goals-foot"><small>{state.xp} lifetime XP · {state.daysActive} day{state.daysActive === 1 ? '' : 's'} on the Lane</small></li>
        </ul>
      )}
    </div>
  )
}
