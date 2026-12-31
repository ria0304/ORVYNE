import { useCallback, useEffect, useMemo, useState } from "react"
import { useGameRuntime, useGameState } from "../runtime/useGameRuntime"
import {
  HOTBAR_SIZE, INVENTORY_CATEGORIES, STORAGE_SIZE,
  assignToSlot, catalogItems, consumeSlot, createInventoryItem, emptySlots,
  matchesInventoryFilter, normalizeInventorySlots, ownedPlaceableItems, placeableFurnitureType, transferSlot,
  type InventoryCategory, type InventorySlot,
} from "../../lib/inventory"

interface Props {
  /** Place a placeable stack into the home build (kind is a furniture type). */
  onPlaceItem?: (kind: string, label: string) => void
  /** Unified ownership record: purchased pieces appear here for placement. */
  ownedItems?: { item_id: string; quantity?: number }[]
  /** Mall catalogue, joined with ownership to resolve product names/kinds. */
  mallProducts?: { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string }[]
}

type Zone = 'slots' | 'storage'

/**
 * Inventory manager restored in the redesigned shell (Shop & Inventory
 * drawer, below the mall): searchable catalogue, 9 hotbar slots and 24
 * storage slots persisted server-side via /api/inventory/state. Every
 * mutation saves immediately and says so; failures reload server truth
 * instead of pretending the edit landed.
 */
export function InventoryPanel({ onPlaceItem, ownedItems = [], mallProducts = [] }: Props) {
  const runtime = useGameRuntime()
  const { inventory } = useGameState()
  const [slots, setSlots] = useState<InventorySlot[]>(() => emptySlots(HOTBAR_SIZE))
  const [storage, setStorage] = useState<InventorySlot[]>(() => emptySlots(STORAGE_SIZE))
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [saveState, setSaveState] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState<InventoryCategory | 'all'>('all')
  const [selected, setSelected] = useState<{ zone: Zone; index: number }>({ zone: 'slots', index: 0 })
  const [targetSlot, setTargetSlot] = useState(0)

  const load = useCallback(async () => {
    try {
      const res = await runtime.api.get('/api/inventory/state')
      setSlots(normalizeInventorySlots(res.slots, HOTBAR_SIZE))
      setStorage(normalizeInventorySlots(res.storage, STORAGE_SIZE))
      setLoadError(null)
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Inventory unavailable')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void load() }, [load])

  const persist = useCallback(async (nextSlots: InventorySlot[], nextStorage: InventorySlot[]) => {
    setSlots(nextSlots)
    setStorage(nextStorage)
    setSaveState('Saving…')
    setError(null)
    try {
      await runtime.api.put('/api/inventory/state', { slots: nextSlots, storage: nextStorage })
      setSaveState('Saved')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save inventory')
      setSaveState('')
      void load()
    }
  }, [load])

  const catalogue = useMemo(
    () => catalogItems().filter(item => matchesInventoryFilter(createInventoryItem(item.id), category, query)),
    [category, query],
  )

  // Pieces the player actually owns (mall purchases mirrored into the unified
  // ownership record) joined with the catalogue, so buying furniture at the
  // shops really puts it in your hands for the home build.
  const ownedPlaceables = useMemo(
    () => ownedPlaceableItems(ownedItems, mallProducts).filter(entry => {
      const item = createInventoryItem(entry.inventoryId)
      return matchesInventoryFilter(item, category, query) || entry.name.toLowerCase().includes(query.trim().toLowerCase())
    }),
    [ownedItems, mallProducts, category, query],
  )

  const selectedItem = selected.zone === 'slots' ? slots[selected.index] : storage[selected.index]
  const placeKind = selectedItem ? placeableFurnitureType(selectedItem) : null

  const addToSlot = (id: string) => {
    void persist(assignToSlot(slots, targetSlot, createInventoryItem(id)), storage)
    setSelected({ zone: 'slots', index: targetSlot })
  }

  const moveSelectedToStorage = () => {
    const item = slots[selected.index]
    if (!item) return
    const target = storage.findIndex(entry => entry?.id === item.id)
    const empty = storage.indexOf(null)
    const dest = target >= 0 ? target : empty
    if (dest < 0) {
      setError('Storage is full — free a slot first.')
      return
    }
    const moved = transferSlot(slots, selected.index, storage, dest)
    void persist(moved.from, moved.to)
    setSelected({ zone: 'storage', index: dest })
  }

  const takeSelectedFromStorage = () => {
    const item = storage[selected.index]
    if (!item) return
    const moved = transferSlot(storage, selected.index, slots, targetSlot)
    void persist(moved.to, moved.from)
    setSelected({ zone: 'slots', index: targetSlot })
  }

  const removeOne = () => {
    if (selected.zone === 'slots') void persist(consumeSlot(slots, selected.index), storage)
    else void persist(slots, consumeSlot(storage, selected.index))
  }

  if (loading) return <p className="ory-note" role="status">Loading your inventory…</p>
  if (loadError) {
    return (
      <p className="ory-error" role="alert">
        Inventory unavailable: {loadError}{' '}
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void load()}>Retry</button>
      </p>
    )
  }

  const slotGrid = (zone: Zone, entries: InventorySlot[], label: string) => (
    <section aria-label={label}>
      <h3>{label}</h3>
      <div className="ory-inv-grid">
        {entries.map((entry, index) => (
          <button
            key={`${zone}-${index}`}
            type="button"
            aria-label={`${label === 'Inventory slots' ? 'Inventory' : 'Storage'} slot ${index + 1}: ${entry?.id ?? 'empty'}`}
            className={selected.zone === zone && selected.index === index ? 'active' : ''}
            onClick={() => {
              setSelected({ zone, index })
              if (zone === 'slots') setTargetSlot(index)
            }}
          >
            <strong>{entry ? `${entry.icon} ${entry.label}` : '—'}</strong>
            <span>{entry ? `×${entry.quantity}` : 'empty'}</span>
          </button>
        ))}
      </div>
    </section>
  )

  return (
    <>
      <section aria-label="Inventory manager">
        <h3>Your inventory</h3>
        <p className="ory-note">
          Nine carry slots and twenty-four storage slots, saved to your account. Pick a slot,
          add catalogue pieces (same piece stacks), move stacks between carry and storage,
          and place furniture straight into your home.
        </p>
        <div className="ory-row">
          <label>
            Search items{' '}
            <input aria-label="Search items" value={query} onChange={event => setQuery(event.target.value)} placeholder="lamp, fabric…" />
          </label>
          <label>
            Category{' '}
            <select aria-label="Item category" value={category} onChange={event => setCategory(event.target.value as InventoryCategory | 'all')}>
              <option value="all">All categories</option>
              {INVENTORY_CATEGORIES.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
        </div>
        <div className="ory-inv-catalogue" role="group" aria-label="Owned pieces">
          {ownedPlaceables.map(entry => (
            <button key={entry.inventoryId} type="button" className="ory-btn" onClick={() => addToSlot(entry.inventoryId)}>
              Add owned {entry.name} ×{entry.quantity} to slot
            </button>
          ))}
          {!ownedPlaceables.length && <p className="ory-note">Nothing owned matches yet — buy furniture at the shops and it appears here.</p>}
        </div>
        <div className="ory-inv-catalogue" role="group" aria-label="Catalogue">
          {catalogue.map(item => (
            <button key={item.id} type="button" className="ory-btn ory-btn--ghost" onClick={() => addToSlot(item.id)}>
              Add {item.id} to slot
            </button>
          ))}
          {!catalogue.length && <p className="ory-note">No items match that search.</p>}
        </div>
      </section>

      {slotGrid('slots', slots, 'Inventory slots')}
      {slotGrid('storage', storage, 'Storage slots')}

      <p className="ory-note" role="status" aria-label="Selected item">
        {selectedItem
          ? `${selectedItem.label} ×${selectedItem.quantity}${saveState ? ` · ${saveState}` : ''}`
          : `Nothing selected${saveState ? ` · ${saveState}` : ''}`}
      </p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <div className="ory-drawer-actions">
        {selected.zone === 'slots' && selectedItem && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={moveSelectedToStorage}>Move to storage</button>
        )}
        {selected.zone === 'storage' && selectedItem && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={takeSelectedFromStorage}>Take from storage</button>
        )}
        {selectedItem && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={removeOne}>Remove one</button>
        )}
        {selectedItem && placeKind && onPlaceItem && (
          <button type="button" className="ory-btn ory-btn--primary" onClick={() => onPlaceItem(placeKind, selectedItem.label)}>
            Place in home
          </button>
        )}
      </div>
    </>
  )
}
