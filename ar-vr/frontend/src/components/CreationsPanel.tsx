import { useRef } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { collectionSummaryText, type CollectionSummary, type PendingCollectionAction } from '../lib/collections'

export function CreationsPanel({ collections, name, busy, error, pending, onNameChange, onSave, onRequestRestore, onRequestDelete, onConfirm, onCancel, onClose }: {
  collections: CollectionSummary[]
  name: string
  busy: boolean
  error: string | null
  pending: PendingCollectionAction | null
  onNameChange: (name: string) => void
  onSave: () => void
  onRequestRestore: (collectionId: string) => void
  onRequestDelete: (collectionId: string) => void
  onConfirm: () => void
  onCancel: () => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const button = {
    padding: '0.35rem 0.7rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
    background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer',
  } as const
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Creations" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(640px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>Creations</strong>
        <button onClick={onClose} aria-label="Close creations" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', margin: '8px 0' }}>
        Save a named snapshot of your placed objects, inventory, room functions, discovery and weather. Restoring replaces those parts of your current space.
      </p>
      <div role="group" aria-label="Save current space" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input aria-label="Collection name" value={name} maxLength={120} placeholder="Name this space"
          onChange={e => onNameChange(e.target.value)}
          style={{ flex: 1, minWidth: 220, padding: '0.4rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
        <button style={{ ...button, opacity: name.trim() && !busy ? 1 : 0.5 }} disabled={busy || !name.trim()} onClick={onSave}>Save current space</button>
      </div>
      {error && <p role="alert" style={{ color: 'var(--ory-danger)', fontSize: '0.78rem', marginTop: 8 }}>{error}</p>}
      {pending && (
        <div role="group" aria-label="Confirm collection action" style={{ marginTop: 10, padding: 10, borderRadius: 8, background: 'rgba(216,185,138,0.10)', border: '1px solid var(--ory-gold)' }}>
          <div style={{ fontSize: '0.8rem' }}>
            {pending.action === 'restore' ? 'Replace your current space with this saved snapshot?' : 'Delete this saved space permanently?'}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button style={button} onClick={onCancel}>Cancel</button>
            <button style={{ ...button, borderColor: 'var(--ory-danger)', color: 'var(--ory-danger)' }} onClick={onConfirm}>
              {pending.action === 'restore' ? 'Confirm replace' : 'Confirm delete'}
            </button>
          </div>
        </div>
      )}
      <div role="list" aria-label="Saved spaces" style={{ marginTop: 12, display: 'grid', gap: 8 }}>
        {collections.map(collection => (
          <div key={collection.collection_id} role="listitem" aria-label={`Saved space ${collection.name}`}
            style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 8, alignItems: 'center', padding: 10, background: 'var(--ory-panel)', borderRadius: 8 }}>
            <div>
              <strong>{collection.name}</strong>
              <div style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>{collectionSummaryText(collection)}</div>
              {collection.updated_at && <div style={{ color: 'var(--ory-dim)', fontSize: '0.7rem' }}>{collection.updated_at}</div>}
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button aria-label={`Restore ${collection.name}`} style={button} disabled={busy} onClick={() => onRequestRestore(collection.collection_id)}>Restore</button>
              <button aria-label={`Delete ${collection.name}`} style={button} disabled={busy} onClick={() => onRequestDelete(collection.collection_id)}>Delete</button>
            </div>
          </div>
        ))}
        {!collections.length && <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem' }}>No saved spaces yet. Name your current room layout and save it.</p>}
      </div>
    </div>
  )
}
