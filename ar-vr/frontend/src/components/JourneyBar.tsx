import { JOURNEY_STAGES, journeyProgress, type JourneyState } from '../lib/journey'

/** Home → Style → Shop → Discover → Drive → Belong. Read-only: stages complete by playing, not by clicking. */
export function JourneyBar({ state }: { state: JourneyState }) {
  const { done, total, next } = journeyProgress(state)
  return (
    <div
      role="group"
      aria-label={`Your ORVYNE journey, ${done} of ${total} complete`}
      data-testid="journey-bar"
      className="ory-journey"
    >
      {JOURNEY_STAGES.map((stage, i) => (
        <span key={stage.id} className="ory-journey-stage-wrap">
          <span
            data-testid={`journey-${stage.id}`}
            data-done={state[stage.id] ? 'true' : 'false'}
            title={`${stage.label}: ${stage.hint}${state[stage.id] ? ' (done)' : ''}`}
            className="ory-journey-stage"
            data-complete={state[stage.id] ? 'true' : 'false'}
          >
            <span aria-hidden className="ory-journey-badge">{stage.icon}</span>
            <span>{stage.label}{state[stage.id] ? ' ✓' : ''}</span>
          </span>
          {i < JOURNEY_STAGES.length - 1 && <span aria-hidden className="ory-journey-arrow">→</span>}
        </span>
      ))}
      {next && <span className="ory-journey-next">Next: {next.hint}</span>}
    </div>
  )
}
