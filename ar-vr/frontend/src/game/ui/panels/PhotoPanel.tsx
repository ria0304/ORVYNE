import { useRef, useState } from 'react'
import { extractPhotoTags } from '../photoMatchMath'
import type { PhotoMatchResult } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'
import type { Look } from '../../state/types'

export function PhotoPanel({ onSay, onWearLook, onFashionChanged }: {
  onSay: (line: string) => void; onWearLook: (look: Look) => void; onFashionChanged?: () => void
}) {
  const gw = useGameRuntime().gateway
  const runtime = useGameRuntime()
  const [result, setResult] = useState<PhotoMatchResult | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const save = async () => {
    if (!result?.suggested_look.items.length) return
    setBusy(true); setError('')
    try {
      await gw.style.saveStyleLook('Photo Recreation', result.suggested_look.items)
      setSaved(true)
      onSay('Photo recreation saved to your lookbook.')
      onFashionChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the recreation.')
    } finally { setBusy(false) }
  }

  const onFile = async (file: File | undefined) => {
    if (!file) return
    setBusy(true); setError(''); setResult(null); setSaved(false)
    try {
      // R2 D7 local-only: decode + quantise on-device; only colour tags are
      // sent for matching. The photo bytes never leave the browser.
      const bitmap = await createImageBitmap(file).catch(() => null)
      const canvas = document.createElement('canvas')
      canvas.width = 96
      canvas.height = 96
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new Error('Canvas unavailable.')
      if (bitmap) {
        ctx.drawImage(bitmap, 0, 0, 96, 96)
        bitmap.close()
      } else {
        const url = URL.createObjectURL(file)
        try {
          const image = await new Promise<HTMLImageElement>((resolve, reject) => {
            const img = new Image()
            img.onload = () => resolve(img)
            img.onerror = () => reject(new Error('That photo could not be read.'))
            img.src = url
          })
          ctx.drawImage(image, 0, 0, 96, 96)
        } finally {
          URL.revokeObjectURL(url)
        }
      }
      const tags = extractPhotoTags(ctx.getImageData(0, 0, 96, 96))
      let wardrobe: unknown[] = []
      try {
        await runtime.services.wya.loadWardrobe(true)
        wardrobe = runtime.getState().inventory.wardrobe
      } catch { wardrobe = [] }
      const next = await gw.style.photoMatchTags(tags, wardrobe)
      setResult(next)
      onSay(next.luna_line)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Photo match failed.')
    } finally { setBusy(false) }
  }

  const clearPhoto = () => {
    setResult(null); setSaved(false); setError('')
    if (inputRef.current) inputRef.current.value = ''
  }

  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Bring a real outfit photo. Luna reads its colours and bands right here in your browser and recreates the look from your wardrobe.</p>
      <p className="ory-note">Local-only: your photo never leaves this device — only its extracted colour tags are sent for matching, and Clear removes the result from this screen.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <input
        ref={inputRef} type="file" accept="image/png,image/jpeg,image/webp" className="ory-style-file"
        aria-label="Outfit photo"
        onChange={event => { void onFile(event.target.files?.[0]); event.target.value = '' }}
      />
      {busy && <p className="ory-note">Reading your photo’s colours…</p>}
      {result && (
        <div className="ory-style-result">
          <p className="ory-eyebrow">Extracted palette</p>
          <div className="ory-style-photo-swatches">
            {result.extracted.colours.map(c => (
              <span key={c.hex} className="ory-style-photo-swatch">
                <i style={{ background: c.hex }} aria-hidden />
                <small>{c.hex} · {c.share}%<br />{c.families.join(', ')}</small>
              </span>
            ))}
          </div>
          <p>
            {result.extracted.mood} · {result.extracted.silhouette} · {result.extracted.contrast} contrast
            {' · '}match <strong>{result.match_score}/100</strong>
            {' · '}pool: {result.pool_source === 'wardrobe' ? 'your wardrobe' : 'starter capsule'}
          </p>
          <h3 className="ory-mission-season">Suggested recreation</h3>
          {result.suggested_look.items.map(item => (
            <div key={`${item.slot}-${item.item_id}`} className="ory-style-rank-row">
              <span><i className="ory-style-dot" style={{ background: item.color }} aria-hidden /> {item.slot} — {item.name}</span>
              <span>{item.color}</span>
            </div>
          ))}
          {result.suggested_look.items.length === 0 && (
            <p className="ory-note">No close wardrobe match yet — the palette readout above still tells your style story.</p>
          )}
          <div className="ory-drawer-actions">
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={busy || saved || !result.suggested_look.items.length}
              onClick={() => void save()}
            >
              {saved ? 'Saved to lookbook ✓' : 'Save to lookbook'}
            </button>
            <button
              type="button" className="ory-btn ory-btn--primary" disabled={!result.suggested_look.items.length}
              onClick={() => onWearLook(result.suggested_look)}
            >
              Wear this recreation
            </button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={clearPhoto}>
              Clear photo &amp; result
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
