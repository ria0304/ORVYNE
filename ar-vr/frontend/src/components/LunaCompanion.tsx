import { LUNA_EXPRESSIONS, type LunaExpression } from '../lib/environment'
import {
  LUNA_ACCESSORIES, LUNA_THEME_PRESETS,
  type LunaProfile, type LunaTheme,
} from '../lib/luna'
import { lunaExpressionForTime } from '../lib/realism'

const SHELL_SWATCHES = ['#4a3d67', '#3d4a67', '#3d6755', '#674a3d', '#67553d', '#3d5f67']
const EYE_SWATCHES = ['#00ffcc', '#ffd166', '#74b9ff', '#ff8fab', '#a7f3d0', '#c4b5fd']

/** Controls for Luna, the companion robot that follows the player inside the viewer. */
export function LunaCompanion({ expression, following, auto, profile, note, onToggleFollowing, onSetExpression, onToggleAuto, onUpdateProfile }: {
  expression: LunaExpression
  following: boolean
  auto: boolean
  profile: LunaProfile
  note?: string
  onToggleFollowing: () => void
  onSetExpression: (e: LunaExpression) => void
  onToggleAuto: () => void
  onUpdateProfile: (patch: Partial<LunaProfile>) => void
}) {
  const timeOfDay = (new Date().getHours() / 23)
  const hourBasedExpression = lunaExpressionForTime(timeOfDay)

  return (
    <div className="ory-luna-companion">
      <strong className="ory-luna-companion-title">{profile.name}</strong>
      <button className="ory-luna-chip" data-active={following} onClick={onToggleFollowing}>
        {following ? 'Following' : 'Staying'}
      </button>
      <button className="ory-luna-chip" data-active={auto} onClick={onToggleAuto} title="Mood follows the time of day">
        Auto mood
      </button>
      {LUNA_EXPRESSIONS.map(e => (
        <button key={e} className="ory-luna-chip" data-active={!auto && e === expression || e === hourBasedExpression} onClick={() => onSetExpression(e)}>
          {e}
        </button>
      ))}
      {auto && hourBasedExpression !== expression && (
        <small style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>
          Luna is {hourBasedExpression} (time of day)
        </small>
      )}
      <div className="ory-luna-swatches" role="group" aria-label="Luna theme">
        <span className="ory-luna-swatch-label">Theme</span>
        {(Object.keys(LUNA_THEME_PRESETS) as LunaTheme[]).map(theme => {
          const preset = LUNA_THEME_PRESETS[theme]
          return (
            <button
              key={theme}
              type="button"
              className="ory-luna-chip"
              data-active={profile.theme === theme}
              aria-pressed={profile.theme === theme}
              onClick={() => onUpdateProfile({
                theme,
                shellColor: preset.shellColor,
                eyeColor: preset.eyeColor,
                accentColor: preset.accentColor,
              })}
            >
              {preset.label}
            </button>
          )
        })}
      </div>
      <div className="ory-luna-swatches" role="group" aria-label="Luna shell colour">
        <span className="ory-luna-swatch-label">Shell</span>
        {SHELL_SWATCHES.map(color => (
          <button
            key={color}
            type="button"
            className="ory-luna-swatch"
            style={{ background: color }}
            aria-label={`Shell colour ${color}`}
            aria-pressed={profile.shellColor === color}
            data-active={profile.shellColor === color}
            onClick={() => onUpdateProfile({ shellColor: color })}
          />
        ))}
      </div>
      <div className="ory-luna-swatches" role="group" aria-label="Luna eye colour">
        <span className="ory-luna-swatch-label">Eyes</span>
        {EYE_SWATCHES.map(color => (
          <button
            key={color}
            type="button"
            className="ory-luna-swatch"
            style={{ background: color }}
            aria-label={`Eye colour ${color}`}
            aria-pressed={profile.eyeColor === color}
            data-active={profile.eyeColor === color}
            onClick={() => onUpdateProfile({ eyeColor: color })}
          />
        ))}
      </div>
      <div className="ory-luna-swatches" role="group" aria-label="Luna accessory">
        <span className="ory-luna-swatch-label">Extra</span>
        {LUNA_ACCESSORIES.map(accessory => (
          <button
            key={accessory}
            type="button"
            className="ory-luna-chip"
            data-active={profile.accessory === accessory}
            aria-pressed={profile.accessory === accessory}
            onClick={() => onUpdateProfile({ accessory })}
          >
            {accessory}
          </button>
        ))}
      </div>
      {note && <small role="status" className="ory-luna-swatch-note">{note}</small>}
    </div>
  )
}
