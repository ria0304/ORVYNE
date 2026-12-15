import { useEffect, useState } from 'react'
import type { MagazineCoverData } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'

export function MagazinePanel({ onSay }: { onSay: (line: string) => void }) {
  const gw = useGameRuntime().gateway
  const [cover, setCover] = useState<MagazineCoverData | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    gw.style.getMagazine()
      .then(next => { if (active) setCover(next.cover) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Magazine unavailable.') })
    return () => { active = false }
  }, [])

  const generate = async (force: boolean) => {
    setBusy(true); setError('')
    try {
      const next = await gw.style.generateMagazine(force)
      setCover(next.cover)
      onSay(next.cover.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not build the cover.')
    } finally { setBusy(false) }
  }

  const download = async (format: 'svg' | 'png') => {
    if (!cover) return
    setBusy(true)
    try {
      const path = `/api/style/magazine/${encodeURIComponent(cover.cover_id)}/image.svg`
      if (format === 'png') {
        await gw.style.downloadStylePng(path, 'orvyne-magazine-cover.png')
      } else {
        await gw.style.downloadStyleSvg(path, 'orvyne-magazine-cover.svg')
      }
      onSay('Magazine cover downloaded — front page energy.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed.')
    } finally { setBusy(false) }
  }

  return (
    <div className="ory-style-panel">
      {error && <p className="ory-error" role="alert">{error}</p>}
      {cover ? (
        <>
          <div className="ory-mag-cover">
            <p className="ory-mag-masthead">{cover.masthead}</p>
            <p className="ory-mag-issue">{cover.issue}</p>
            <div
              className="ory-mag-hero"
              style={{ background: `linear-gradient(135deg, ${cover.palette.join(', ') || '#C68B59'})` }}
              aria-hidden
            >
              <span className="ory-mag-initial" style={{ background: cover.avatar_primary }}>{cover.avatar_initial}</span>
              <strong>{cover.display_name}</strong>
            </div>
            <p className="ory-mag-headline">“{cover.headline}”</p>
            <ul className="ory-style-list">
              {cover.cover_lines.map(line => <li key={line}>{line}</li>)}
            </ul>
          </div>
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void generate(true)}>Rebuild cover</button>
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void download('svg')}>Download SVG</button>
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void download('png')}>Download PNG</button>
          </div>
        </>
      ) : (
        <>
          <p className="ory-lead">At season’s end the Lane prints a cover from your best look — headline written from your style history.</p>
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void generate(false)}>
              {busy ? 'Printing…' : 'Print my magazine cover'}
            </button>
          </div>
        </>
      )}
    </div>
  )
}

// ------------------------------------------------------------------- dance

const DANCE_APPROACH_MS = 1600
