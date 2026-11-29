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
    padding: '0.35rem 0.7rem', borderRadius: 6, border: '1px solid #334155',
    background: 'rgba(255,255,255,0.05)', color: '#e0e7ff', cursor: 'pointer',
  } as const
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Creations" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(640px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'rgba(15,23,42,0.94)', border: '1px solid #3b82f6', borderRadius: 10, color: '#e0e7ff', boxShadow: '0 8px 30px rgba(0,0,0,0.5)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>Creations</strong>
        <button onClick={onClose} aria-label="Close creations" style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer' }}>✕</button>
      </div>
      <p style={{ color: '#94a3b8', fontSize: '0.78rem', margin: '8px 0' }}>
        Save a named snapshot of your placed objects, inventory, room functions, discovery and weather. Restoring replaces those parts of your current space.
      </p>
      <div role="group" aria-label="Save current space" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input aria-label="Collection name" value={name} maxLength={120} placeholder="Name this space"
          onChange={e => onNameChange(e.target.value)}
          style={{ flex: 1, minWidth: 220, padding: '0.4rem 0.6rem', borderRadius: 6, border: '1px solid #334155', background: '#0f172a', color: '#e0e7ff' }} />
        <button style={{ ...button, opacity: name.trim() && !busy ? 1 : 0.5 }} disabled={busy || !name.trim()} onClick={onSave}>Save current space</button>
      </div>
      {error && <p role="alert" style={{ color: '#f87171', fontSize: '0.78rem', marginTop: 8 }}>{error}</p>}
      {pending && (
        <div role="group" aria-label="Confirm collection action" style={{ marginTop: 10, padding: 10, borderRadius: 8, background: 'rgba(59,130,246,0.12)', border: '1px solid #3b82f6' }}>
          <div style={{ fontSize: '0.8rem' }}>
            {pending.action === 'restore' ? 'Replace your current space with this saved snapshot?' : 'Delete this saved space permanently?'}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button style={button} onClick={onCancel}>Cancel</button>
            <button style={{ ...button, borderColor: '#f87171', color: '#fecaca' }} onClick={onConfirm}>
              {pending.action === 'restore' ? 'Confirm replace' : 'Confirm delete'}
            </button>
          </div>
        </div>
      )}
      <div role="list" aria-label="Saved spaces" style={{ marginTop: 12, display: 'grid', gap: 8 }}>
        {collections.map(collection => (
          <div key={collection.collection_id} role="listitem" aria-label={`Saved space ${collection.name}`}
            style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 8, alignItems: 'center', padding: 10, background: '#0b1220', borderRadius: 8 }}>
            <div>
              <strong>{collection.name}</strong>
              <div style={{ color: '#94a3b8', fontSize: '0.75rem' }}>{collectionSummaryText(collection)}</div>
              {collection.updated_at && <div style={{ color: '#64748b', fontSize: '0.7rem' }}>{collection.updated_at}</div>}
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button aria-label={`Restore ${collection.name}`} style={button} disabled={busy} onClick={() => onRequestRestore(collection.collection_id)}>Restore</button>
              <button aria-label={`Delete ${collection.name}`} style={button} disabled={busy} onClick={() => onRequestDelete(collection.collection_id)}>Delete</button>
            </div>
          </div>
        ))}
        {!collections.length && <p style={{ color: '#94a3b8', fontSize: '0.78rem' }}>No saved spaces yet. Name your current room layout and save it.</p>}
      </div>
    </div>
  )
}
