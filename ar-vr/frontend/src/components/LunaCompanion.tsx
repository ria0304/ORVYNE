import { LUNA_EXPRESSIONS, type LunaExpression } from '../lib/environment'

/** Controls for Luna, the companion orb that follows the player inside the viewer. */
export function LunaCompanion({ expression, following, auto, onToggleFollowing, onSetExpression, onToggleAuto }: {
  expression: LunaExpression
  following: boolean
  auto: boolean
  onToggleFollowing: () => void
  onSetExpression: (e: LunaExpression) => void
  onToggleAuto: () => void
}) {
  return (
    <div className="ory-luna-companion">
      <strong className="ory-luna-companion-title">Luna</strong>
      <button className="ory-luna-chip" data-active={following} onClick={onToggleFollowing}>
        {following ? 'Following' : 'Staying'}
      </button>
      <button className="ory-luna-chip" data-active={auto} onClick={onToggleAuto} title="Mood follows the time of day">
        Auto mood
      </button>
      {LUNA_EXPRESSIONS.map(e => (
        <button key={e} className="ory-luna-chip" data-active={!auto && e === expression} onClick={() => onSetExpression(e)}>
          {e}
        </button>
      ))}
    </div>
  )
}
