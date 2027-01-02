import { useEffect, useMemo, useState } from 'react'
import type { MemoryEntryRow } from '../net/socialApi'
import { useGameRuntime } from '../runtime/useGameRuntime'

const FILTERS: Array<{ key: string | null; label: string }> = [
  { key: null, label: 'All' },
  { key: 'pet', label: 'Pets' },
  { key: 'reminder', label: 'Reminders' },
  { key: 'activity', label: 'Activity' },
  { key: 'capture', label: 'Captures' },
  { key: 'purchase', label: 'Purchases' },
  { key: 'achievement', label: 'Achievements' },
]

function dayLabel(iso: string | null | undefined): string {
  if (!iso) return 'Earlier'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return 'Earlier'
  const today = new Date()
  const sameDay = date.getFullYear() === today.getFullYear()
    && date.getMonth() === today.getMonth()
    && date.getDate() === today.getDate()
  return sameDay ? 'Today' : date.toISOString().slice(0, 10)
}

/**
 * Personal timeline (Memories drawer): the signed-in user's own merged
 * history (activity, captures, purchases, pets, reminders, achievements)
 * from the gateway timeline endpoint, groupable/filterable, with
 * per-user favourites that persist server-side.
 */
export function MemoriesTimeline() {
  const gw = useGameRuntime().gateway
  const [entries, setEntries] = useState<MemoryEntryRow[]>([])
  const [favouriteIds, setFavouriteIds] = useState<Set<string>>(new Set())
  const [favouriteTitles, setFavouriteTitles] = useState<string[]>([])
  const [filter, setFilter] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const loadFavourites = () => gw.social.listMemoryFavourites()
    .then(rows => {
      setFavouriteIds(new Set(rows.map(row => row.memory_id)))
      setFavouriteTitles(rows.map(row => row.snapshot?.title ?? row.memory_id))
    })
    .catch(() => setFavouriteTitles([]))

  useEffect(() => {
    gw.social.loadTimeline(filter ? [filter] : undefined)
      .then(setEntries)
      .catch(() => setError('Your timeline could not be loaded right now.'))
    void loadFavourites()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter])

  const groups = useMemo(() => {
    const byDay = new Map<string, MemoryEntryRow[]>()
    for (const entry of entries) {
      const label = dayLabel(entry.at)
      const bucket = byDay.get(label) ?? []
      bucket.push(entry)
      byDay.set(label, bucket)
    }
    return [...byDay.entries()]
  }, [entries])

  const toggleFavourite = async (entry: MemoryEntryRow) => {
    setBusy(true)
    try {
      if (favouriteIds.has(entry.memory_id)) {
        await gw.social.removeMemoryFavourite(entry.memory_id)
      } else {
        await gw.social.addMemoryFavourite(entry.memory_id, {
          source: entry.source,
          title: entry.title,
          at: entry.at ?? null,
          detail: entry.detail ?? {},
        })
      }
      await loadFavourites()
    } catch {
      setError('That favourite could not be saved right now.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-label="Personal timeline">
      <h3 className="ory-mission-season">Your timeline</h3>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <div className="ory-row" role="group" aria-label="Filter timeline">
        {FILTERS.map(item => (
          <button
            key={item.label} type="button"
            className={`ory-btn ory-btn--ghost${filter === item.key ? ' active' : ''}`}
            onClick={() => setFilter(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {groups.length === 0 && !error && (
        <p className="ory-note">Nothing here yet — reminders, pets, purchases and little wins will gather here.</p>
      )}
      {groups.map(([label, bucket]) => (
        <section key={label} aria-label={label}>
          <h4>{label}</h4>
          {bucket.map(entry => (
            <div key={entry.memory_id} className="ory-codex-item">
              <span>{entry.title}</span>
              <button
                type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                aria-label={favouriteIds.has(entry.memory_id) ? `Unfavourite ${entry.title}` : `Favourite ${entry.title}`}
                onClick={() => void toggleFavourite(entry)}
              >
                {favouriteIds.has(entry.memory_id) ? 'Favourited ★' : 'Favourite ★'}
              </button>
            </div>
          ))}
        </section>
      ))}
      <section aria-label="Favourite memories">
        <h4>Favourite memories</h4>
        {favouriteTitles.length === 0 && <p className="ory-note">No favourites yet — star a moment above to keep it here.</p>}
        {favouriteTitles.map((title, i) => <p key={`${title}-${i}`}>{title}</p>)}
      </section>
    </section>
  )
}
