import { BreakdownBars, Swatches } from './shared'
import { useEffect, useState } from 'react'
import { STARTER_LOOKS } from '../../state/mission'
import type { CostumeBrief, CostumeRating } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'
import type { Look, LookItem } from '../../state/types'

export function CostumePanel({ look, onSay, onFashionChanged }: {
  look: Look | null; onSay: (line: string) => void; onFashionChanged?: () => void
}) {
  const gw = useGameRuntime().gateway
  const [briefs, setBriefs] = useState<CostumeBrief[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [source, setSource] = useState<string>('current')
  const [result, setResult] = useState<{ rating: CostumeRating; quote: string; coins: number } | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    gw.style.getCostumeBriefs()
      .then(next => {
        if (!active) return
        setBriefs(next.briefs)
        setSelectedId(prev => prev ?? next.briefs[0]?.id ?? null)
      })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Briefs unavailable.') })
    return () => { active = false }
  }, [])

  const brief = briefs.find(b => b.id === selectedId) ?? null
  const submitItems: LookItem[] = source === 'current'
    ? (look?.items ?? [])
    : (STARTER_LOOKS.find(l => l.id === source)?.items ?? [])

  const submit = async () => {
    if (!brief || !submitItems.length) return
    setBusy(true); setError(''); setSaved(false)
    try {
      const next = await gw.style.submitCostume(brief.id, submitItems)
      setResult({ rating: next.rating, quote: next.client_quote, coins: next.rewards.coins })
      onSay(`Costume for ${brief.client}: ${next.rating.total}/100. ${next.client_quote}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Submission failed.')
    } finally { setBusy(false) }
  }

  const save = async () => {
    if (!brief || !result?.rating.items.length) return
    setBusy(true); setError('')
    try {
      await gw.style.saveStyleLook(`${brief.title} costume`, result.rating.items)
      setSaved(true)
      onSay('Costume saved to your lookbook — wear it again anytime.')
      onFashionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the costume.')
    } finally { setBusy(false) }
  }

  if (error && !briefs.length) return <p className="ory-error" role="alert">{error}</p>
  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Neighbours commission story costumes — a ghost story, a beach wedding, a cyberpunk night. Design the look, get rated on the brief.</p>
      <div className="ory-chip-row" role="tablist" aria-label="Costume briefs">
        {briefs.map(b => (
          <button
            key={b.id} type="button" role="tab" aria-selected={b.id === selectedId}
            className={b.id === selectedId ? 'active' : ''}
            onClick={() => { setSelectedId(b.id); setResult(null) }}
          >
            {b.title}{b.my_best_total ? ` · best ${b.my_best_total}` : ''}
          </button>
        ))}
      </div>
      {brief && (
        <>
          <p className="ory-eyebrow">{brief.client} commissions you</p>
          <h3 className="ory-style-headline">{brief.title}</h3>
          <p>{brief.story}</p>
          <p className="ory-code">Needs · {brief.required.join(' + ').replaceAll('_', ' ')}</p>
          <p className="ory-note">Colour family: {brief.tags.join(', ')}</p>
          <div className="ory-chip-row" role="radiogroup" aria-label="Look to submit">
            <button type="button" className={source === 'current' ? 'active' : ''} disabled={!look} onClick={() => setSource('current')}>
              My current look{look ? ` (${look.name})` : ''}
            </button>
            {STARTER_LOOKS.map(starter => (
              <button key={starter.id} type="button" className={source === starter.id ? 'active' : ''} onClick={() => setSource(starter.id)}>
                {starter.name}
              </button>
            ))}
          </div>
          {result && (
            <div className="ory-result">
              <strong>{result.rating.total} / 100</strong>
              <div className="ory-stars">{'★'.repeat(result.rating.stars)}{'☆'.repeat(Math.max(0, 3 - result.rating.stars))}</div>
              <BreakdownBars rows={[
                { label: 'Brief fit', score: result.rating.breakdown.brief_fit, max: 35 },
                { label: 'Completeness', score: result.rating.breakdown.completeness, max: 20 },
                { label: 'Harmony', score: result.rating.breakdown.harmony, max: 15 },
                { label: 'Originality', score: result.rating.breakdown.originality, max: 10 },
                { label: 'Story details', score: result.rating.breakdown.story_details, max: 5 },
                { label: 'Sustainability (re-worn pieces)', score: result.rating.breakdown.sustainability ?? 0, max: 15 },
              ]} />
              <p>{result.quote}</p>
              {result.rating.keyword_hits.length > 0 && (
                <p className="ory-note">Story details noticed: {result.rating.keyword_hits.join(', ')}</p>
              )}
              {result.coins > 0 && <p className="ory-note">⛁ +{result.coins} ORV commission fee</p>}
            </div>
          )}
          <div className="ory-drawer-actions">
            {result && result.rating.items.length > 0 && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || saved} onClick={() => void save()}>
                {saved ? 'Saved to lookbook ✓' : 'Save costume to lookbook'}
              </button>
            )}
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !submitItems.length} onClick={() => void submit()}>
              {busy ? 'Presenting to ' + brief.client + '…' : `Present to ${brief.client}`}
            </button>
          </div>
        </>
      )}
      {briefs.length === 0 && !brief && <p className="ory-note">Loading briefs…</p>}
    </div>
  )
}
