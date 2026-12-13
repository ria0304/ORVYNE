import { useRef } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import {
  MEMORY_SOURCES, filterMemories, formatMemoryTime, groupByDay, sourceLabel,
  type MemoryEntry, type MemoryFavourite, type MemorySource,
} from '../lib/memories'

const buttonStyle = {
  padding: '0.25rem 0.55rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
  background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer', fontSize: '0.7rem',
} as const

const iconFor = (source: MemorySource) => MEMORY_SOURCES.find(item => item.key === source)?.icon ?? '✦'

const detailText = (record: Record<string, unknown>): string => {
  for (const key of ['message', 'text', 'note', 'name', 'pet_name', 'category', 'product_id', 'location_tag', 'room_id', 'venue_id', 'kind']) {
    const value = record?.[key]
    if (typeof value === 'string' && value.trim()) return value.trim()
  }
  return ''
}

/** Personal ORVYNE timeline with source filters and favourites. */
export function MemoriesPanel({ memories, favourites, activeSources, busy, error, onToggleSource, onFavourite, onUnfavourite, onClose }: {
  memories: MemoryEntry[]
  favourites: MemoryFavourite[]
  activeSources: MemorySource[]
  busy: boolean
  error: string | null
  onToggleSource: (source: MemorySource) => void
  onFavourite: (entry: MemoryEntry) => void
  onUnfavourite: (memoryId: string) => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const visible = filterMemories(memories, activeSources)
  const days = groupByDay(visible)
  const favouriteIds = new Set(favourites.map(item => item.memoryId))

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="ORVYNE memories" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(720px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>ORVYNE memories</strong>
        <button onClick={onClose} aria-label="Close memories" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', margin: '8px 0' }}>
        Your personal timeline across the home, wardrobe, Galleria, pets, reminders and achievements. Only you can see it.
      </p>

      <div role="group" aria-label="Filter memories" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
        {MEMORY_SOURCES.map(source => {
          const active = activeSources.includes(source.key)
          return (
            <button key={source.key} type="button" style={{ ...buttonStyle, borderColor: active ? 'var(--ory-gold)' : 'var(--ory-line-strong)' }}
              aria-pressed={active} onClick={() => onToggleSource(source.key)}>
              {source.icon} {source.label}
            </button>
          )
        })}
      </div>

      {error && <p role="alert" style={{ color: 'var(--ory-danger)', fontSize: '0.78rem' }}>{error}</p>}

      <section aria-label="Favourite memories" style={{ marginBottom: 12 }}>
        <strong style={{ fontSize: '0.82rem' }}>Favourites</strong>
        {favourites.length === 0 ? (
          <p style={{ color: 'var(--ory-muted)', fontSize: '0.74rem', margin: '4px 0' }}>Star a memory to keep it here.</p>
        ) : (
          <ul style={{ listStyle: 'none', margin: '6px 0 0', padding: 0, display: 'grid', gap: 4 }}>
            {favourites.map(favourite => (
              <li key={favourite.memoryId} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.76rem' }}>
                <span aria-hidden="true">★</span>
                <span style={{ flex: 1 }}>{favourite.snapshot.title}{detailText(favourite.snapshot.detail) && <small style={{ display: 'block', color: 'var(--ory-muted)' }}>{detailText(favourite.snapshot.detail)}</small>}</span>
                <small style={{ color: 'var(--ory-muted)' }}>{sourceLabel(favourite.snapshot.source)}</small>
                <button type="button" style={buttonStyle} disabled={busy} aria-label={`Remove favourite ${favourite.snapshot.title}`}
                  onClick={() => onUnfavourite(favourite.memoryId)}>Remove</button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {busy && <p role="status" style={{ color: 'var(--ory-muted)', fontSize: '0.76rem' }}>Loading your memories…</p>}
      {!busy && visible.length === 0 && (
        <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', padding: '0.75rem', border: '1px dashed var(--ory-line-strong)', borderRadius: 8 }}>
          Nothing here yet. Live in your home, shop, care for a pet or ask Luna to remind you - it will appear on this timeline.
        </p>
      )}

      {days.map(day => (
        <section key={day.day} aria-label={day.label} style={{ marginTop: 10 }}>
          <h3 style={{ margin: '0 0 4px', fontSize: '0.72rem', textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--ory-gold)' }}>{day.label}</h3>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 3 }}>
            {day.entries.map(entry => (
              <li key={entry.memoryId} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0', borderBottom: '1px solid var(--ory-line)' }}>
                <span aria-hidden="true" style={{ width: 18, textAlign: 'center' }}>{iconFor(entry.source)}</span>
                <span style={{ flex: 1, fontSize: '0.78rem' }}>{entry.title}{(detailText(entry.detail) || detailText(entry.ref)) && <small style={{ display: 'block', color: 'var(--ory-muted)', fontSize: '0.7rem' }}>{detailText(entry.detail) || detailText(entry.ref)}</small>}</span>
                <small style={{ color: 'var(--ory-muted)', fontSize: '0.68rem' }}>{formatMemoryTime(entry.at)}</small>
                <button type="button" style={{ ...buttonStyle, padding: '0.1rem 0.4rem' }}
                  aria-label={`${favouriteIds.has(entry.memoryId) ? 'Unfavourite' : 'Favourite'} ${entry.title}`}
                  aria-pressed={favouriteIds.has(entry.memoryId)} disabled={busy}
                  onClick={() => favouriteIds.has(entry.memoryId) ? onUnfavourite(entry.memoryId) : onFavourite(entry)}>
                  {favouriteIds.has(entry.memoryId) ? '★' : '☆'}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}
