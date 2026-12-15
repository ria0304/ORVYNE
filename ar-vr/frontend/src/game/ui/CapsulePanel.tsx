import { useEffect, useState } from 'react'
import type { WardrobeItem } from '../net/fashionApi'
import type { CapsuleScore } from '../net/styleApi'
import { useGameRuntime, useGameState } from '../runtime/useGameRuntime'
import { STARTER_LOOKS } from '../state/mission'

/** Starter-capsule pieces every player owns (same pool photo-match uses). */
const STARTER_PIECES: WardrobeItem[] = STARTER_LOOKS.flatMap(look =>
  look.items.map(item => ({
    item_id: item.item_id, name: item.name, category: item.slot, color: item.color,
  })))

/**
 * Capsule Wardrobe Challenge (R2 D5): pick exactly 10 pieces from your
 * wardrobe; the gateway enumerates the distinct outfits they make across
 * climates and scores versatility, re-wear and harmony. First scoring of a
 * capsule pays XP once and grows your Green Score by its versatility.
 */

export function CapsulePanel({ onSay }: { onSay: (line: string) => void }) {
  const runtime = useGameRuntime()
  const wardrobe = useGameState().inventory.wardrobe
  const [items, setItems] = useState<WardrobeItem[]>([])
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [result, setResult] = useState<CapsuleScore | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    void runtime.services.wya.loadWardrobe()
  }, [runtime])

  useEffect(() => {
    let active = true
    Promise.resolve(wardrobe)
      .then(next => {
        if (!active) return
        // Pool = owned wardrobe + starter capsule (always available, and
        // the only pool a brand-new account has).
        const owned = new Set(next.map(item => item.item_id))
        setItems([...next, ...STARTER_PIECES.filter(piece => !owned.has(piece.item_id))])
      })
      .catch(() => { if (active) setItems(STARTER_PIECES) })
    return () => { active = false }
  }, [wardrobe])

  const toggle = (index: number) => {
    setResult(null)
    setPicked(prev => {
      const next = new Set(prev)
      if (next.has(index)) next.delete(index)
      else if (next.size < 10) next.add(index)
      return next
    })
  }

  const submit = async () => {
    if (picked.size !== 10 || busy) return
    setBusy(true)
    setError('')
    try {
      const chosen = items.filter((_, i) => picked.has(i))
      const next = await runtime.gateway.style.scoreCapsule(chosen)
      setResult(next)
      onSay(`Luna: “${next.luna_line}”`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Capsule could not be scored.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Ten pieces, as many outfits as you can honestly make. Luna scores versatility, climate cover and re-wear — and a capsule that truly works grows your Green Score.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <p className="ory-note">{picked.size}/10 pieces picked{items.length ? ` · ${items.length} in your wardrobe` : ''}</p>
      <div className="ory-style-rank-list">
        {items.map((item, index) => {
          const id = `${item.item_id}-${index}`
          const checked = picked.has(index)
          return (
            <label key={id} className="ory-style-rank-row" style={{ cursor: 'pointer' }}>
              <span>
                <input
                  type="checkbox" checked={checked} disabled={!checked && picked.size >= 10}
                  onChange={() => toggle(index)} aria-label={`Include ${item.name} in capsule`}
                />{' '}
                <i className="ory-style-dot" style={{ background: item.color }} aria-hidden /> {item.category ?? 'piece'} — {item.name}
              </span>
              <span>{item.color}</span>
            </label>
          )
        })}
        {items.length === 0 && !error && <p className="ory-note">Loading your wardrobe…</p>}
      </div>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || picked.size !== 10} onClick={() => void submit()}>
          {busy ? 'Counting outfits…' : 'Score my capsule'}
        </button>
      </div>
      {result && (
        <div className="ory-style-result">
          <p className="ory-eyebrow">Capsule verdict</p>
          <p>
            <strong>{result.total}/100</strong> · {result.outfits} distinct outfits
            {' · '}versatility {result.breakdown.versatility} · climate {result.breakdown.climate}
            {' · '}re-wear {result.breakdown.rewear} · harmony {result.breakdown.harmony}
          </p>
          <p className="ory-note">
            Climates covered: {Object.entries(result.climates).filter(([, ok]) => ok).map(([k]) => k).join(', ') || 'none yet'}
            {' · '}Green +{result.green_awarded} (score {result.green_score})
            {' · '}XP +{result.xp_awarded}{result.replayed ? ' (already scored — replays pay nothing)' : ''}
          </p>
          {result.outfit_examples.map(example => (
            <p key={example} className="ory-note">• {example}</p>
          ))}
        </div>
      )}
    </div>
  )
}
