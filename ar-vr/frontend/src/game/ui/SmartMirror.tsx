import { useEffect, useState, type ReactNode } from 'react'
import type { SeasonResult } from '../net/styleApi'
import { useGameRuntimeOptional } from '../runtime/useGameRuntime'
import { breakdownHints } from '../state/mission'
import type { Look, Rating } from '../state/types'
import { harmonyPercent, itemMatchesPalette, paletteMatchPercent, wheelPoints } from './smartMirrorMath'

/**
 * Smart Mirror (Pack 5, F5.2): the starter-look picker (children, from
 * Drawers) plus a live colour-harmony wheel and an on-demand style check.
 * The check calls the gateway's preview judge — same deterministic scoring
 * as missions, labelled as such, and it grants nothing. Luna comments on
 * the weakest axis in plain language via onSay.
 */

function HarmonyWheel({ look, season }: { look: Look | null; season: SeasonResult | null }) {
  const items = look?.items ?? []
  const points = wheelPoints(items)
  const harmony = harmonyPercent(items)
  // R2 D1: the wheel tints to the saved colour season — in-palette pieces
  // get the gold ring, and the match % sits beside raw harmony.
  const palette = season?.season ? season.palette : []
  const match = palette.length > 0 ? paletteMatchPercent(items, palette) : null
  return (
    <div className="ory-mirror-wheel" aria-label={`Colour harmony ${harmony} percent`}>
      <svg viewBox="-1.25 -1.25 2.5 2.5" width="168" height="168" role="img">
        <circle cx="0" cy="0" r="1" fill="none" stroke="rgba(216,185,138,0.35)" strokeWidth="0.04" />
        <circle cx="0" cy="0" r="0.55" fill="none" stroke="rgba(216,185,138,0.18)" strokeWidth="0.03" />
        {points.map((point, index) => {
          const inPalette = palette.length > 0 && itemMatchesPalette(point.color, palette)
          return (
            <g key={`${point.label}-${index}`}>
              <line x1="0" y1="0" x2={point.x} y2={point.y} stroke="rgba(244,239,231,0.25)" strokeWidth="0.02" />
              <circle cx={point.x} cy={point.y} r="0.17" fill={point.color}
                stroke={inPalette ? '#d8b98a' : '#f4efe7'} strokeWidth={inPalette ? 0.055 : 0.03}>
                <title>{point.label}</title>
              </circle>
            </g>
          )
        })}
      </svg>
      <div className="ory-mirror-wheel-meta">
        <strong>{harmony}%</strong>
        <small>colour harmony</small>
        <span>{items.length ? `${items.length} pieces in this look` : 'No look picked yet'}</span>
        {season?.season && match !== null && (
          <>
            <strong>{match}%</strong>
            <small>in your {season.label ?? season.season} palette</small>
            <span aria-label={`${season.label ?? season.season} palette swatches`}>
              {palette.map(hex => (
                <i key={hex} title={hex}
                  style={{ display: 'inline-block', width: 12, height: 12, borderRadius: 3, background: hex, marginRight: 3, border: '1px solid rgba(244,239,231,0.4)' }} />
              ))}
            </span>
          </>
        )}
      </div>
    </div>
  )
}

function lunaComment(rating: Rating): string {
  const hints = breakdownHints(rating)
  const weakest = [...hints].sort((a, b) => a.score - b.score)[0]
  if (rating.total >= 78) return `That sings — ${rating.total} points. The ${weakest.label.toLowerCase()} is the only place left to play.`
  if (rating.total >= 55) return `Close. The quickest win: ${weakest.hint.replace(/^[+−]\s*/, '')}.`
  return `Not there yet — start with this: ${weakest.hint.replace(/^[+−]\s*/, '')}.`
}

export function SmartMirror({ look, busy, onConfirm, onClose, onSay, theme, children }: {
  look: Look | null
  busy: boolean
  onConfirm: () => void
  onClose: () => void
  onSay?: (line: string) => void
  theme?: string
  children: ReactNode
}) {
  const runtime = useGameRuntimeOptional()
  const [rating, setRating] = useState<Rating | null>(null)
  const [checking, setChecking] = useState(false)
  const [checkError, setCheckError] = useState('')
  const [season, setSeason] = useState<SeasonResult | null>(null)

  // R2 D1: saved colour season tints the harmony wheel when one exists;
  // silence on failure (the wheel still works untinted).
  useEffect(() => {
    let active = true
    runtime?.gateway.style.getColourSeason()
      .then(next => { if (active && next.season) setSeason(next) })
      .catch(() => undefined)
    return () => { active = false }
  }, [runtime])

  const checkLook = async () => {
    if (!look) return
    setChecking(true)
    setCheckError('')
    try {
      if (!runtime) throw new Error('The mirror check is unavailable right now — nothing was scored.')
      const response = await runtime.gateway.progression.scorePreview(look.items, theme || 'signature')
      setRating(response.rating)
      onSay?.(`Luna: “${lunaComment(response.rating)}”`)
    } catch (err) {
      setCheckError(err instanceof Error ? err.message : 'The mirror check is unavailable right now — nothing was scored.')
    } finally {
      setChecking(false)
    }
  }

  return (
    <>
      <p className="ory-lead">Choose the look you want to walk out wearing — the mirror checks colour harmony live. You can change it here again.</p>
      {children}
      <HarmonyWheel look={look} season={season} />
      {rating && (
        <div className="ory-mirror-score">
          <strong>{rating.total} / 100</strong>
          <span>judged by {rating.judge} ({rating.source ?? 'local-deterministic'}) — preview only, nothing granted</span>
          <ul className="ory-breakdown">
            {breakdownHints(rating).map(hint => (
              <li key={hint.key}>
                <span>{hint.label} <b>{hint.score}</b></span>
                <small className={hint.positive ? 'ory-hint-good' : 'ory-hint-bad'}>{hint.hint}</small>
              </li>
            ))}
          </ul>
        </div>
      )}
      {checkError && <p className="ory-error" role="alert">{checkError}</p>}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Not yet</button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={!look || checking} onClick={() => void checkLook()}>
          {checking ? 'Checking…' : 'Check this look'}
        </button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy} onClick={onConfirm}>
          {busy ? 'Saving…' : 'Wear this look'}
        </button>
      </div>
      <p className="ory-note">Starter capsule · authored slice pieces. The WYA wardrobe and saved outfits arrive with their own system — open Wardrobe for everything you own.</p>
    </>
  )
}
