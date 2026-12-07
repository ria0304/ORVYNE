import type { CSSProperties } from 'react'
import type { WardrobeItem } from '../lib/wardrobe3d'
import type { CompareLook } from '../lib/tryOnCompare'

export type TryOnPreviewState = 'idle' | 'generating' | 'ready' | 'unavailable'

export interface TryOnWorkspaceProps {
  items: WardrobeItem[] | null
  loading: boolean
  error: string | null
  selectedId: string | null
  onSelect: (id: string | null) => void
  onRetryBrowse: () => void
  previewState: TryOnPreviewState
  previewUrl: string | null
  previewError: string | null
  onGenerate: () => void
  onRetryPreview: () => void
  onPreviewError: () => void
  /** Recent previews kept for side-by-side comparison (optional). */
  looks?: CompareLook[]
  onRemoveLook?: (itemId: string) => void
}

const stackStyle: CSSProperties = { display: 'grid', gap: 8 }
const messageStyle: CSSProperties = { margin: 0, color: 'var(--ory-text)' }
const hintStyle: CSSProperties = { margin: 0, color: 'var(--ory-muted)', fontSize: '0.8rem' }
const errorStyle: CSSProperties = {
  padding: '0.6rem',
  border: '1px solid rgba(248, 113, 113, 0.6)',
  borderRadius: 8,
  background: 'rgba(127, 29, 29, 0.2)',
  color: 'var(--ory-danger)',
}
const retryStyle: CSSProperties = {
  marginTop: 8,
  padding: '0.35rem 0.65rem',
  border: '1px solid rgba(248, 113, 113, 0.7)',
  borderRadius: 8,
  background: 'rgba(127, 29, 29, 0.35)',
  color: 'var(--ory-danger)',
  cursor: 'pointer',
}
const listStyle: CSSProperties = { display: 'grid', gap: 6, margin: 0, padding: 0, listStyle: 'none' }
const itemStyle = (selected: boolean): CSSProperties => ({
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'flex-start',
  gap: 2,
  width: '100%',
  padding: '0.55rem 0.65rem',
  textAlign: 'left',
  border: `1px solid ${selected ? 'var(--ory-tryon)' : 'rgba(148, 163, 184, 0.35)'}`,
  borderRadius: 8,
  background: selected ? 'rgba(245, 158, 11, 0.16)' : 'rgba(255, 255, 255, 0.04)',
  color: 'var(--ory-text)',
  cursor: 'pointer',
})
const detailStyle: CSSProperties = {
  padding: '0.6rem',
  border: '1px solid rgba(245, 158, 11, 0.45)',
  borderRadius: 8,
  background: 'rgba(120, 53, 15, 0.18)',
}
const generateStyle = (enabled: boolean): CSSProperties => ({
  padding: '0.5rem 0.75rem',
  border: '1px solid rgba(245, 158, 11, 0.8)',
  borderRadius: 8,
  background: enabled ? 'rgba(245, 158, 11, 0.25)' : 'rgba(148, 163, 184, 0.12)',
  color: enabled ? 'var(--ory-tryon)' : 'var(--ory-muted)',
  cursor: enabled ? 'pointer' : 'not-allowed',
})
const previewStyle: CSSProperties = {
  width: '100%',
  maxHeight: 220,
  objectFit: 'contain',
  borderRadius: 8,
  border: '1px solid rgba(245, 158, 11, 0.35)',
}

const itemName = (item: WardrobeItem) => item.name ?? item.item_id
const itemMeta = (item: WardrobeItem) => [item.category, item.color, item.fabric, item.brand].filter(Boolean).join(' · ')

export function TryOnWorkspace({
  items,
  loading,
  error,
  selectedId,
  onSelect,
  onRetryBrowse,
  previewState,
  previewUrl,
  previewError,
  onGenerate,
  onRetryPreview,
  onPreviewError,
  looks,
  onRemoveLook,
}: TryOnWorkspaceProps) {
  const selected = items?.find(item => item.item_id === selectedId) ?? null
  const busy = previewState === 'generating'
  const canGenerate = !!selected?.image_url && !busy

  return (
    <div aria-label="TryOn fitting workspace" style={stackStyle}>
      {loading && (
        <p role="status" aria-label="WYA garments status" style={messageStyle}>Loading WYA garments…</p>
      )}

      {!loading && error && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{error}</p>
          <button type="button" aria-label="Retry WYA browse" style={retryStyle} onClick={onRetryBrowse}>Retry wardrobe</button>
        </div>
      )}

      {!loading && !error && items?.length === 0 && (
        <p style={messageStyle}>No garments in WYA yet. Add items in WYA, then retry the browse.</p>
      )}

      {!loading && !error && !!items?.length && (
        <>
          <p style={hintStyle}>Select a garment with a photo, then generate a fitting preview.</p>
          <div role="list" aria-label="TryOn garments" style={listStyle}>
            {items.map(item => {
              const isSelected = item.item_id === selectedId
              const meta = itemMeta(item)
              return (
                <div role="listitem" key={item.item_id}>
                  <button
                    type="button"
                    aria-label={`Select ${itemName(item)} for fitting`}
                    aria-pressed={isSelected}
                    style={itemStyle(isSelected)}
                    onClick={() => onSelect(isSelected ? null : item.item_id)}
                  >
                    <strong>{itemName(item)}</strong>
                    {meta && <span style={hintStyle}>{meta}</span>}
                    {!item.image_url && <span style={hintStyle}>No photo available</span>}
                  </button>
                </div>
              )
            })}
          </div>
        </>
      )}

      <div role="region" aria-label="Fitting garment" style={detailStyle}>
        {selected ? (
          <>
            <strong>{itemName(selected)}</strong>
            {itemMeta(selected) && <div style={hintStyle}>{itemMeta(selected)}</div>}
            {!selected.image_url && <p style={hintStyle}>This garment has no photo, so TryOn cannot use it.</p>}
          </>
        ) : (
          <p style={hintStyle}>No garment selected. Choose one above before generating.</p>
        )}
      </div>

      <button
        type="button"
        aria-label="Generate TryOn preview"
        disabled={!canGenerate}
        style={generateStyle(canGenerate)}
        onClick={onGenerate}
      >
        {busy ? 'Generating…' : 'Generate preview'}
      </button>

      {previewState === 'generating' && (
        <p role="status" aria-label="TryOn generation status" style={messageStyle}>Generating TryOn preview…</p>
      )}
      {previewError && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{previewError}</p>
          {!!selected?.image_url && !busy && (
            <button type="button" aria-label="Retry TryOn preview" style={retryStyle} onClick={onRetryPreview}>Retry preview</button>
          )}
        </div>
      )}

      {previewState === 'ready' && previewUrl && (
        <img src={previewUrl} alt="Generated TryOn preview" style={previewStyle} onError={onPreviewError} />
      )}

      {!!looks && looks.length > 1 && (
        <div role="region" aria-label="Compare looks" style={stackStyle}>
          <p style={hintStyle}>Compare looks (image previews from TryOn)</p>
          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${looks.length}, minmax(0, 1fr))`, gap: 6 }}>
            {looks.map(look => (
              <figure key={look.itemId} style={{ margin: 0, display: 'grid', gap: 4 }}>
                <img
                  src={look.url}
                  alt={`TryOn look: ${look.name}`}
                  style={{ ...previewStyle, maxHeight: 160 }}
                  onError={() => onRemoveLook?.(look.itemId)}
                />
                <figcaption style={hintStyle}>{look.name}</figcaption>
                {onRemoveLook && (
                  <button type="button" aria-label={`Remove ${look.name} from comparison`} style={retryStyle} onClick={() => onRemoveLook(look.itemId)}>
                    Remove
                  </button>
                )}
              </figure>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
