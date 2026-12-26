import { useEffect, useState } from 'react'
import { Swatches } from './shared'
import type { Forecast } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'
import type { Look } from '../../state/types'

export function ForecastPanel({ look, dayIndex, weather, onSay }: {
  look: Look | null; dayIndex: number; weather: string; onSay: (line: string) => void
}) {
  const gw = useGameRuntime().gateway
  const [forecast, setForecast] = useState<Forecast | null>(null)
  const [rating, setRating] = useState<{ total: number; stars: number; follows: boolean; line: string; coins: number } | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    setRating(null)
    gw.style.getForecast(dayIndex, weather)
      .then(next => { if (active) setForecast(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Forecast unavailable.') })
    return () => { active = false }
  }, [dayIndex, weather])

  const rate = async () => {
    if (!look) return
    setBusy(true); setError('')
    try {
      const next = await gw.style.rateForecast(dayIndex, weather, look.items)
      setRating({
        total: next.rating.total, stars: next.rating.stars,
        follows: next.rating.follows_forecast, line: next.rating.luna_line, coins: next.rewards.coins,
      })
      onSay(next.rating.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not rate the look.')
    } finally { setBusy(false) }
  }

  if (error && !forecast) return <p className="ory-error" role="alert">{error}</p>
  if (!forecast) return <p className="ory-note">Luna is reading the sky…</p>
  return (
    <div className="ory-style-panel">
      <p className="ory-eyebrow">{forecast.day_label} · {forecast.season} · {forecast.weather}</p>
      <h3 className="ory-style-headline">{forecast.headline}</h3>
      <ul className="ory-style-list">
        {forecast.wear_today.map(line => <li key={line}>{line}</li>)}
      </ul>
      {forecast.palette_hint.length > 0 && (
        <p className="ory-note">Your {forecast.palette_label} hint <Swatches colours={forecast.palette_hint} size={20} /></p>
      )}
      <div className="ory-looks">
        {look ? (
          <div className="ory-style-worn">
            <strong>Wearing: {look.name}</strong>
            <Swatches colours={look.items.map(i => i.color)} size={20} />
          </div>
        ) : <p className="ory-note">Pick a look at the mirror first, then Luna rates it against today's sky.</p>}
      </div>
      {rating && (
        <div className="ory-result">
          <strong>{rating.total} / 100</strong>
          <div className="ory-stars">{'★'.repeat(rating.stars)}{'☆'.repeat(Math.max(0, 3 - rating.stars))}</div>
          <p>{rating.line}</p>
          {rating.coins > 0 && <p className="ory-note">⛁ +{rating.coins} ORV forecast bonus</p>}
        </div>
      )}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy} onClick={() => void rate()}>
          {busy ? 'Checking the sky…' : 'Rate my look for today'}
        </button>
      </div>
    </div>
  )
}
