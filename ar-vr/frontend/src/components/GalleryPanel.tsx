import { useEffect, useRef, useState } from 'react'
import { apiBlob } from '../lib/api'
import { useFocusTrap } from '../hooks/useFocusTrap'
import type { CaptureSummary } from '../lib/captures'

export function GalleryPanel({ captures, name, busy, error, pendingDelete, canCapture, onNameChange, onCapture, onRequestDelete, onConfirmDelete, onCancelDelete, onClose }: {
  captures: CaptureSummary[]
  name: string
  busy: boolean
  error: string | null
  pendingDelete: string | null
  canCapture: boolean
  onNameChange: (name: string) => void
  onCapture: () => void
  onRequestDelete: (captureId: string) => void
  onConfirmDelete: () => void
  onCancelDelete: () => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [images, setImages] = useState<Record<string, string>>({})
  useFocusTrap(ref)
  useEffect(() => {
    let alive = true
    const created: string[] = []
    void Promise.all(captures.map(async capture => {
      try {
        const blob = await apiBlob(capture.image_url)
        const url = URL.createObjectURL(blob)
        if (!alive) {
          URL.revokeObjectURL(url)
          return
        }
        created.push(url)
        setImages(prev => ({ ...prev, [capture.capture_id]: url }))
      } catch {
        return
      }
    }))
    return () => {
      alive = false
      created.forEach(url => URL.revokeObjectURL(url))
      setImages({})
    }
  }, [captures])

  const button = {
    padding: '0.35rem 0.7rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
    background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer',
  } as const
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Gallery" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(720px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>Gallery</strong>
        <button onClick={onClose} aria-label="Close gallery" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', margin: '8px 0' }}>
        Capture the current rendered view as a private PNG. Captures stay tied to your signed-in ORVYNE account.
      </p>
      <div role="group" aria-label="Capture current view" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input aria-label="Capture name" value={name} maxLength={120} placeholder="Name this view"
          onChange={e => onNameChange(e.target.value)}
          style={{ flex: 1, minWidth: 220, padding: '0.4rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
        <button style={{ ...button, opacity: canCapture && name.trim() && !busy ? 1 : 0.5 }} disabled={!canCapture || busy || !name.trim()} onClick={onCapture}>Capture view</button>
      </div>
      {!canCapture && <p style={{ color: 'var(--ory-warn)', fontSize: '0.75rem', marginTop: 6 }}>The 3D view is not ready to capture yet.</p>}
      {error && <p role="alert" style={{ color: 'var(--ory-danger)', fontSize: '0.78rem', marginTop: 8 }}>{error}</p>}
      {pendingDelete && (
        <div role="group" aria-label="Confirm capture delete" style={{ marginTop: 10, padding: 10, borderRadius: 8, background: 'rgba(56,189,248,0.12)', border: '1px solid var(--ory-gold)' }}>
          <div style={{ fontSize: '0.8rem' }}>Delete this capture permanently?</div>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button style={button} onClick={onCancelDelete}>Cancel</button>
            <button style={{ ...button, borderColor: 'var(--ory-danger)', color: 'var(--ory-danger)' }} onClick={onConfirmDelete}>Confirm delete</button>
          </div>
        </div>
      )}
      <div role="list" aria-label="Saved captures" style={{ marginTop: 12, display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 10 }}>
        {captures.map(capture => (
          <div key={capture.capture_id} role="listitem" aria-label={`Capture ${capture.name}`}
            style={{ padding: 8, background: 'var(--ory-panel)', borderRadius: 8, border: '1px solid var(--ory-line)' }}>
            {images[capture.capture_id]
              ? <img src={images[capture.capture_id]} alt={capture.name} style={{ width: '100%', height: 110, objectFit: 'cover', borderRadius: 6, background: 'var(--ory-void)' }} />
              : <div style={{ width: '100%', height: 110, borderRadius: 6, background: 'var(--ory-void)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--ory-dim)', fontSize: '0.75rem' }}>Loading image…</div>}
            <strong style={{ display: 'block', marginTop: 6, fontSize: '0.82rem' }}>{capture.name}</strong>
            <div style={{ color: 'var(--ory-muted)', fontSize: '0.7rem' }}>{capture.room_id || 'Free placement'}</div>
            <div style={{ color: 'var(--ory-dim)', fontSize: '0.68rem' }}>{capture.created_at || ''}</div>
            <button aria-label={`Delete ${capture.name}`} style={{ ...button, marginTop: 6, width: '100%' }} disabled={busy} onClick={() => onRequestDelete(capture.capture_id)}>Delete</button>
          </div>
        ))}
        {!captures.length && <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', gridColumn: '1 / -1' }}>No captures yet. Name a view and capture what you see.</p>}
      </div>
    </div>
  )
}
