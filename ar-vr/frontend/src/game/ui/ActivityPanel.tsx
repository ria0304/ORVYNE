import { useEffect, useState } from 'react'
import type { GameRuntime } from '../runtime/gameRuntime'
import {
  activityPercent, remainingSeconds,
  type ActivityMechanic, type ActivityState, type DestinationActivity,
} from '../../lib/destinationActivities'

interface Props {
  runtime: GameRuntime
  activity: DestinationActivity
  state: ActivityState
}

const MECHANIC_LABEL: Record<ActivityMechanic, string> = {
  explore: 'Explore',
  collect: 'Collect',
  skill: 'Skill',
  timed: 'Timed',
  social: 'Social',
  relax: 'Relax',
}

const ACTION_LABEL: Record<ActivityMechanic, string> = {
  explore: 'Look closer',
  collect: 'Gather',
  skill: 'Act on the marker',
  timed: 'Take a step',
  social: 'Join in',
  relax: 'Settle in',
}

export function ActivityPanel({ runtime, activity, state }: Props) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = globalThis.setInterval(() => setNow(Date.now()), 100)
    return () => globalThis.clearInterval(timer)
  }, [state.activityId, state.startedAt])

  const percent = activityPercent(state)
  const seconds = remainingSeconds(state, now)
  const phase = activity.mechanic === 'skill' ? runtime.arcadePhaseAt(now) : null
  const inGold = phase !== null && phase >= 0.4 && phase <= 0.6
  const hint = activity.mechanic === 'skill'
    ? 'Press Act when the marker crosses the gold zone.'
    : activity.mechanic === 'timed'
      ? 'Keep moving — act before the timer runs out.'
      : 'Press E near the station or use Act to make progress.'

  return (
    <section
      className="ory-activity-panel"
      aria-label={`Active activity: ${activity.label}`}
      data-testid="activity-panel"
    >
      <header>
        <span className="ory-activity-kicker">Activity · {MECHANIC_LABEL[activity.mechanic]}</span>
        <button
          type="button"
          className="ory-activity-cancel"
          onClick={() => {
            runtime.cancelDestinationActivity(activity.id)
            runtime.dispatch({ type: 'luna.spoke', text: 'Activity cancelled.' })
          }}
        >
          Leave
        </button>
      </header>
      <strong className="ory-activity-title">{activity.label}</strong>
      <p className="ory-activity-message">{state.message}</p>
      <div
        className="ory-activity-progress"
        role="progressbar"
        aria-label={`${activity.label} progress`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
      >
        <span style={{ width: `${percent}%` }} />
      </div>
      <div className="ory-activity-meta">
        <span>{state.progress} / {state.goal}</span>
        {seconds !== null && <span>⏱ {Math.ceil(seconds)}s left</span>}
      </div>
      {phase !== null && (
        <div className="ory-activity-track" aria-label={inGold ? 'Marker in gold zone' : 'Marker moving'}>
          <span className="ory-activity-zone" />
          <span
            className={`ory-activity-marker${inGold ? ' ory-activity-marker--hit' : ''}`}
            style={{ left: `${Math.round(phase * 100)}%` }}
          />
        </div>
      )}
      <p className="ory-activity-hint">{hint}</p>
      <button
        type="button"
        className="ory-btn ory-btn--primary ory-activity-act"
        onClick={() => runtime.actDestinationActivity(activity.id)}
      >
        {ACTION_LABEL[activity.mechanic]}
      </button>
    </section>
  )
}
