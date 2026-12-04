import { JOURNEY_STAGES, journeyProgress, type JourneyState } from '../lib/journey'

/** Home → Style → Shop → Discover → Drive → Belong. Read-only: stages complete by playing, not by clicking. */
export function JourneyBar({ state }: { state: JourneyState }) {
  const { done, total, next } = journeyProgress(state)
  return (
    <div
      role="group"
      aria-label={`Your ORVYNE journey, ${done} of ${total} complete`}
      data-testid="journey-bar"
      style={{
        position: 'absolute', top: 44, left: '50%', transform: 'translateX(-50%)', zIndex: 9,
        display: 'flex', alignItems: 'center', gap: 6, padding: '6px 10px', maxWidth: 'calc(100% - 16px)',
        background: 'rgba(15, 23, 42, 0.78)', border: '1px solid rgba(129, 140, 248, 0.45)', borderRadius: 999,
        color: '#e0e7ff', fontSize: 11, backdropFilter: 'blur(6px)', overflowX: 'auto',
      }}
    >
      {JOURNEY_STAGES.map((stage, i) => (
        <span key={stage.id} style={{ display: 'flex', alignItems: 'center', gap: 6, flex: '0 0 auto' }}>
          <span
            data-testid={`journey-${stage.id}`}
            data-done={state[stage.id] ? 'true' : 'false'}
            title={`${stage.label}: ${stage.hint}${state[stage.id] ? ' (done)' : ''}`}
            style={{
              display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 1, minWidth: 44,
              opacity: state[stage.id] ? 1 : 0.5,
            }}
          >
            <span aria-hidden style={{
              width: 26, height: 26, borderRadius: '50%', display: 'grid', placeItems: 'center', fontSize: 13,
              background: state[stage.id] ? 'linear-gradient(135deg,#6366f1,#c084fc)' : 'rgba(148,163,184,0.2)',
              boxShadow: state[stage.id] ? '0 0 10px rgba(167,139,250,0.7)' : 'none',
            }}>{stage.icon}</span>
            <span>{stage.label}{state[stage.id] ? ' ✓' : ''}</span>
          </span>
          {i < JOURNEY_STAGES.length - 1 && <span aria-hidden style={{ opacity: 0.4 }}>→</span>}
        </span>
      ))}
      {next && <span style={{ marginLeft: 6, opacity: 0.75, whiteSpace: 'nowrap' }}>Next: {next.hint}</span>}
    </div>
  )
}
