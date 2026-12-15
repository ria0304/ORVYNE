import { BreakdownBars, Swatches } from './shared'
import { useEffect, useState } from 'react'
import type { Passport } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'

export function PassportPanel({ onSay }: { onSay: (line: string) => void }) {
  const gw = useGameRuntime().gateway
  const [card, setCard] = useState<Passport | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    gw.style.getPassport()
      .then(next => { if (active) setCard(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Passport unavailable.') })
    return () => { active = false }
  }, [])

  const download = async (format: 'svg' | 'png') => {
    setBusy(true)
    try {
      if (format === 'png') {
        await gw.style.downloadStylePng('/api/style/passport/image.svg', 'orvyne-style-passport.png')
      } else {
        await gw.style.downloadStyleSvg('/api/style/passport/image.svg', 'orvyne-style-passport.svg')
      }
      onSay('Style Passport downloaded — portfolio-ready.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed.')
    } finally { setBusy(false) }
  }

  const copyShare = async () => {
    if (!card) return
    try {
      await navigator.clipboard?.writeText(card.share_text)
      onSay('Share text copied — show the Lane who you are.')
    } catch { setError('Clipboard unavailable in this browser.') }
  }

  if (error && !card) return <p className="ory-error" role="alert">{error}</p>
  if (!card) return <p className="ory-note">Stamping your Style Passport…</p>
  return (
    <div className="ory-style-panel">
      <div className="ory-passport-card">
        <div className="ory-passport-avatar" style={{ background: card.primary_color }} aria-hidden>
          {card.avatar_initial}
        </div>
        <div className="ory-passport-meta">
          <p className="ory-eyebrow">Style Passport</p>
          <h3>{card.display_name}</h3>
          <p>{card.rank} · Level {card.style_level} · {card.title}</p>
          <p className="ory-note">
            {card.colour_season_label ? `${card.colour_season_label} palette` : 'Colour season unfolding'}
            {' · '}{card.green_score} Green Score · {card.missions_completed} looks judged
          </p>
        </div>
      </div>
      <section>
        <h3 className="ory-mission-season">Favourite colours</h3>
        <Swatches colours={card.favourite_colours.map(f => f.color)} size={30} />
        <p className="ory-note">{card.favourite_colours.map(f => `${f.color} ×${f.count}`).join(' · ')}</p>
      </section>
      <section>
        <h3 className="ory-mission-season">Top three looks</h3>
        {card.top_looks.length ? card.top_looks.map((look, i) => (
          <div key={look.mission_id} className="ory-style-rank-row">
            <strong>{i + 1}. {look.title}</strong>
            <span>{'★'.repeat(look.stars)}{'☆'.repeat(Math.max(0, 3 - look.stars))} · {look.total}/100</span>
          </div>
        )) : <p className="ory-note">Complete a Lane mission and your best look lands here.</p>}
      </section>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void copyShare()}>Copy share text</button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void download('svg')}>
          {busy ? 'Preparing…' : 'Download SVG'}
        </button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void download('png')}>
          {busy ? 'Preparing…' : 'Download PNG'}
        </button>
      </div>
    </div>
  )
}
