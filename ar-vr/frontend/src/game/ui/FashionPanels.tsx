import { useEffect, useMemo, useState } from 'react'
import type { FitReport, MallProduct, WardrobeItem } from '../net/fashionApi'
import { useGameRuntime, useGameState } from '../runtime/useGameRuntime'
import { hueOf } from './smartMirrorMath'
import { addFittedLook, rankFittedLooks, removeFittedLook, type FittedCompareLook } from '../../lib/tryOnCompare'
import { isInPalette } from '../../lib/styleFeatures'
import type { Look, LookItem } from '../state/types'
import { STARTER_LOOKS } from '../state/mission'
import { LANE_NPCS, lineAt, placeAt } from '../world/npcSchedule'
import { api } from '../../lib/api'

type Slot = LookItem['slot']

const SLOT_FOR: Record<string, Slot> = {
  top: 'top', tops: 'top', shirt: 'top', shirts: 'top', blouse: 'top', sweater: 'top', knit: 'top', knitwear: 'top', tshirt: 'top', 't-shirt': 'top',
  bottom: 'bottom', bottoms: 'bottom', pants: 'bottom', trousers: 'bottom', jeans: 'bottom', skirt: 'bottom', skirts: 'bottom', shorts: 'bottom',
  outer: 'outer', outerwear: 'outer', jacket: 'outer', jackets: 'outer', coat: 'outer', coats: 'outer', blazer: 'outer', cardigan: 'outer',
  dress: 'dress', dresses: 'dress', gown: 'dress', jumpsuit: 'dress',
  shoes: 'shoes', footwear: 'shoes', boots: 'shoes', heels: 'shoes', sneakers: 'shoes', loafers: 'shoes',
  bag: 'bag', bags: 'bag', handbag: 'bag',
  necklace: 'necklace', earrings: 'earrings', ring: 'ring', bracelet: 'bracelet', jewellery: 'necklace', jewelry: 'necklace',
  accessories: 'bag',
}

const SLOT_LABEL: Record<Slot, string> = {
  top: 'Top', outer: 'Outerwear', dress: 'Dress', bottom: 'Bottom', shoes: 'Shoes',
  bag: 'Bag', necklace: 'Necklace', ring: 'Ring', earrings: 'Earrings', bracelet: 'Bracelet',
}

const slotFor = (category = ''): Slot | null => SLOT_FOR[category.toLowerCase().trim()] ?? null

const CATEGORY_ORDER = ['top', 'bottom', 'dress', 'outer', 'shoes', 'bag', 'necklace', 'earrings', 'ring', 'bracelet']

const FALLBACK_COLOURS = ['#C68B59', '#5A3E2B', '#8B5E3C', '#D9B99B', '#7FBFA8', '#6E2B35', '#23202A', '#C9A24A']

const colorOf = (value: string | undefined, index: number): string => {
  if (value && /^#[0-9a-f]{3,8}$/i.test(value)) return value
  if (value && /^[a-z]+$/i.test(value)) {
    const named: Record<string, string> = {
      black: '#23202A', white: '#F1E6D4', cream: '#E9DCC6', ivory: '#F4EFE7', camel: '#C68B59',
      tan: '#C99A7A', brown: '#5A3E2B', indigo: '#3A4B78', blue: '#4A6B8A', green: '#3F6B56',
      rust: '#A9522F', burgundy: '#6E2B35', gold: '#C9A24A', silver: '#B9BEC7', grey: '#77777f',
      gray: '#77777f', rose: '#E08AA8', pink: '#E08AA8', red: '#8D3F3A', yellow: '#D8B15A',
    }
    if (named[value.toLowerCase()]) return named[value.toLowerCase()]
  }
  return FALLBACK_COLOURS[index % FALLBACK_COLOURS.length]
}

function GarmentTile({ color, name }: { color: string; name: string }) {
  return (
    <span className="ory-garment-tile" style={{ '--ory-garment': color } as React.CSSProperties} aria-hidden>
      <i className="ory-hanger-hook" />
      <i className="ory-hanger-arm ory-hanger-arm--left" />
      <i className="ory-hanger-arm ory-hanger-arm--right" />
      <b>{name.slice(0, 1).toUpperCase()}</b>
    </span>
  )
}

function wornFor(look: Look | null, slot: Slot): LookItem | undefined {
  return look?.items.find(item => item.slot === slot)
}

const isWyaItem = (item: WardrobeItem) => !item.item_id.startsWith('mall:') && !item.item_id.startsWith('thrift:')

export function WardrobePanel({
  look, reloadKey, onWear, onWearLook, onTryPiece, onOpenMirror, onOpenShop,
}: {
  look: Look | null
  reloadKey: number
  onWear: (look: Look, slot: Slot) => void
  onWearLook: (look: Look) => void
  onTryPiece?: (piece: LookItem) => void
  onOpenMirror: () => void
  onOpenShop: () => void
}) {
  const runtime = useGameRuntime()
  const inventory = useGameState().inventory
  const items = inventory.wardrobe
  const loading = inventory.wardrobeLoading
  const error = inventory.wardrobeError
  const [filter, setFilter] = useState<Slot | 'all'>('all')
  const [sortMode, setSortMode] = useState<'category' | 'colour' | 'name'>('category')
  const [scanNote, setScanNote] = useState('')
  const [scanBusy, setScanBusy] = useState(false)
  const [paletteTags, setPaletteTags] = useState<string[]>([])
  const [paletteLabel, setPaletteLabel] = useState<string | null>(null)
  const [paletteSwatches, setPaletteSwatches] = useState<string[]>([])
  const [paletteOnly, setPaletteOnly] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState({ name: '', category: '', color: '', fabric: '' })
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [manageBusyId, setManageBusyId] = useState<string | null>(null)
  const [savedLooks, setSavedLooks] = useState<Array<{ look_id: string; name: string; items: Array<Record<string, unknown>> }>>([])
  const [savedLookName, setSavedLookName] = useState('')
  const [savedLookNote, setSavedLookNote] = useState('')
  const [savingLook, setSavingLook] = useState(false)

  const loadSavedLooks = () => {
    api<{ looks?: Array<{ look_id: string; name: string; items?: Array<Record<string, unknown>> }> }>('/api/integrate/looks')
      .then(res => setSavedLooks((res.looks ?? []).map(entry => ({ look_id: entry.look_id, name: entry.name, items: entry.items ?? [] }))))
      .catch(() => setSavedLooks([]))
  }

  useEffect(() => { loadSavedLooks() }, [reloadKey])

  // Colour Season tint: Luna marks wardrobe pieces inside your palette.
  useEffect(() => {
    let active = true
    runtime.gateway.style.getColourSeason()
      .then(next => {
        if (!active || !next.season) return
        setPaletteTags(next.tags ?? [])
        setPaletteLabel(next.label ?? null)
        setPaletteSwatches(next.palette ?? [])
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  useEffect(() => {
    void runtime.services.wya.loadWardrobe(true)
    void runtime.services.inventory.loadOwned(true)
  }, [reloadKey, runtime])

  const grouped = useMemo(() => {
    const rows = items
      .map((item, index) => ({ item, slot: slotFor(item.category), color: colorOf(item.color, index) }))
      .filter((row): row is { item: WardrobeItem; slot: Slot; color: string } => Boolean(row.slot))
      .filter(row => filter === 'all' || row.slot === filter)
      .filter(row => !paletteOnly || isInPalette(row.color, paletteTags))
    if (sortMode === 'colour') {
      rows.sort((a, b) => hueOf(a.color) - hueOf(b.color) || (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    } else if (sortMode === 'name') {
      rows.sort((a, b) => (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    } else {
      rows.sort((a, b) => CATEGORY_ORDER.indexOf(a.slot) - CATEGORY_ORDER.indexOf(b.slot) || (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    }
    return rows
  }, [items, filter, sortMode, paletteOnly, paletteTags])

  const groups = useMemo(() => {
    const map = new Map<Slot, typeof grouped>()
    for (const row of grouped) {
      const list = map.get(row.slot) ?? []
      list.push(row)
      map.set(row.slot, list)
    }
    return [...map.entries()].sort((a, b) => CATEGORY_ORDER.indexOf(a[0]) - CATEGORY_ORDER.indexOf(b[0]))
  }, [grouped])

  const availableSlots = useMemo(() => {
    const set = new Set<Slot>()
    for (const item of items) {
      const slot = slotFor(item.category)
      if (slot) set.add(slot)
    }
    return [...set].sort((a, b) => CATEGORY_ORDER.indexOf(a) - CATEGORY_ORDER.indexOf(b))
  }, [items])

  const onScanFile = (file: File | undefined) => {
    if (!file) return
    setScanBusy(true)
    setScanNote('')
    const reader = new FileReader()
    reader.onload = () => {
      runtime.services.wya.scanAddGarment(String(reader.result ?? ''))
        .then(result => {
          setScanNote(`Added “${result.item.name ?? 'garment'}” to your WYA wardrobe.${result.needs_review ? ' The scan was unsure of its category — tap Edit on the piece to fix it in one go.' : ''}`)
          void runtime.services.wya.loadWardrobe(true)
        })
        .catch(err => setScanNote(err instanceof Error ? err.message : 'WYA wardrobe unavailable — garment not added.'))
        .finally(() => setScanBusy(false))
    }
    reader.onerror = () => { setScanNote('That photo could not be read. Nothing was added.'); setScanBusy(false) }
    reader.readAsDataURL(file)
  }

  const pieceFor = (item: WardrobeItem, slot: Slot, color: string): LookItem => ({
    slot,
    category: item.category ?? slot,
    item_id: toSharedItemId(item),
    name: item.name || SLOT_LABEL[slot],
    color,
    fabric: item.fabric || undefined,
    image_url: item.image_url ?? undefined,
    asset_url: item.asset_url ?? item.representation?.model_url ?? undefined,
    source: item.metal || item.gemstone || item.slot ? 'velaris' : 'wya',
    metadata: {
      ...(item.mall_product_id ? { mall_product_id: item.mall_product_id } : {}),
      ...(item.metal ? { metal: item.metal } : {}),
      ...(item.gemstone ? { gemstone: item.gemstone } : {}),
    },
  })

  /** Catalogue pieces wear by their product id (ownership-checked server-side). */
  const toSharedItemId = (item: WardrobeItem): string => item.mall_product_id ?? item.item_id

  const wear = (item: WardrobeItem, slot: Slot, color: string) => {
    const piece = pieceFor(item, slot, color)
    const base: Look = look ?? { id: 'worn', name: 'Worn look', note: 'Dressed from your wardrobe.', items: [] }
    const kept = base.items.filter(entry => entry.slot !== slot)
    // A dress replaces the top/bottom pairing; the reverse also applies.
    const normalised = slot === 'dress'
      ? kept.filter(entry => entry.slot !== 'top' && entry.slot !== 'bottom')
      : slot === 'top' || slot === 'bottom'
        ? kept.filter(entry => entry.slot !== 'dress')
        : kept
    onWear({ ...base, name: 'Worn look', note: 'Dressed from your wardrobe.', items: [...normalised, piece] }, slot)
    if (isWyaItem(item)) {
      // Best-effort wear record in WYA itself; the outfit is already worn.
      void runtime.services.wya.recordWardrobeWear(item.item_id)
    }
  }

  const startEdit = (item: WardrobeItem) => {
    setEditingId(item.item_id)
    setConfirmDeleteId(null)
    setEditDraft({
      name: item.name ?? '',
      category: item.category ?? '',
      color: item.color ?? '',
      fabric: item.fabric ?? '',
    })
  }

  const saveEdit = async (item: WardrobeItem) => {
    setManageBusyId(item.item_id)
    try {
      await runtime.services.wya.updateWardrobeItem(item.item_id, {
        name: editDraft.name.trim() || undefined,
        category: editDraft.category.trim() || undefined,
        color: editDraft.color.trim() || undefined,
        fabric: editDraft.fabric.trim() || undefined,
      })
      setEditingId(null)
      setScanNote(`“${editDraft.name || item.name || 'Piece'}” updated in your WYA wardrobe.`)
      void runtime.services.wya.loadWardrobe(true)
    } catch (err) {
      setScanNote(err instanceof Error ? err.message : 'That edit could not be saved.')
    } finally {
      setManageBusyId(null)
    }
  }

  const removeItem = async (item: WardrobeItem) => {
    setManageBusyId(item.item_id)
    try {
      await runtime.services.wya.deleteWardrobeItem(item.item_id)
      setConfirmDeleteId(null)
      setScanNote(`“${item.name || 'Piece'}” removed from your WYA wardrobe.`)
      void runtime.services.wya.loadWardrobe(true)
    } catch (err) {
      setScanNote(err instanceof Error ? err.message : 'That piece could not be removed.')
    } finally {
      setManageBusyId(null)
    }
  }

  const lookFromSaved = (saved: { look_id: string; name: string; items: Array<Record<string, unknown>> }): Look => ({
    id: saved.look_id,
    name: saved.name,
    note: 'Saved look',
    items: saved.items.flatMap(raw => {
      const slot = String(raw.slot ?? '') as Slot
      const itemId = String(raw.item_id ?? '')
      if (!itemId || !(slot in SLOT_LABEL)) return []
      const source = raw.source
      return [{
        slot,
        category: String(raw.category ?? slot),
        item_id: itemId,
        name: String(raw.name ?? itemId),
        color: String(raw.color ?? '#888888'),
        fabric: typeof raw.fabric === 'string' ? raw.fabric : undefined,
        image_url: typeof raw.image_url === 'string' ? raw.image_url : undefined,
        asset_url: typeof raw.asset_url === 'string' ? raw.asset_url : undefined,
        source: source === 'wya' || source === 'tryon' || source === 'velaris' || source === 'crafted' || source === 'custom' ? source : undefined,
        metadata: (raw.metadata && typeof raw.metadata === 'object' ? raw.metadata : undefined) as LookItem['metadata'],
      }]
    }),
  })

  const saveCurrentLook = async () => {
    if (!look?.items.length || !savedLookName.trim()) return
    setSavingLook(true)
    setSavedLookNote('')
    try {
      await api('/api/integrate/save-look', {
        method: 'POST',
        body: JSON.stringify({
          name: savedLookName.trim(),
          garment_type: 'outfit',
          items: look.items.map(piece => ({
            kind: piece.source === 'velaris' ? 'velaris_design' : 'avatar_outfit',
            slot: piece.slot,
            source: piece.source ?? 'wya',
            item_id: piece.item_id,
            name: piece.name,
            category: piece.category,
            color: piece.color,
            fabric: piece.fabric,
            image_url: piece.image_url,
            asset_url: piece.asset_url,
            metadata: piece.metadata ?? {},
          })),
        }),
      })
      setSavedLookName('')
      setSavedLookNote(`Saved “${look.name}” as a look.`)
      loadSavedLooks()
    } catch (err) {
      setSavedLookNote(err instanceof Error ? err.message : 'That look could not be saved.')
    } finally {
      setSavingLook(false)
    }
  }

  const deleteSavedLook = async (lookId: string) => {
    try {
      await api(`/api/integrate/looks/${encodeURIComponent(lookId)}`, { method: 'DELETE' })
      loadSavedLooks()
    } catch {
      setSavedLookNote('That look could not be deleted right now.')
    }
  }

  return (
    <div className="ory-wardrobe-panel">
      {paletteLabel && (
        <div className="ory-palette-tint" role="status">
          <span>◐ Your {paletteLabel} palette</span>
          <span className="ory-style-swatches" aria-hidden>
            {paletteSwatches.map(c => <i key={c} style={{ background: c, width: 20, height: 20 }} title={c} />)}
          </span>
          <small className="ory-note">Pieces with a green dot sit in your season palette.</small>
        </div>
      )}
      <div className="ory-wearing">
        <p className="ory-eyebrow">Wearing now</p>
        <div className="ory-slot-row">
          {(['top', 'bottom', 'outer', 'dress', 'shoes'] as Slot[]).map(slot => {
            const piece = wornFor(look, slot)
            return (
              <div key={slot} className={`ory-slot${piece ? ' filled' : ''}`}>
                <small>{SLOT_LABEL[slot]}</small>
                <span style={{ background: piece?.color ?? 'rgba(255,255,255,0.05)' }} />
                <em>{piece?.name ?? 'Empty'}</em>
              </div>
            )
          })}
        </div>
        <p className="ory-note">Jewellery slots — necklace, earrings, ring, bracelet — sit over the Look. WYA is the one wardrobe; TryOn is fitting only.</p>
      </div>

      <section className="ory-wardrobe-group ory-starter-capsule">
        <div className="ory-starter-head">
          <h3>Starter capsule</h3>
          <small>Authored looks that always fit</small>
        </div>
        <div className="ory-look-grid">
          {STARTER_LOOKS.map(starter => {
            const worn = starter.items.every(piece => wornFor(look, piece.slot)?.item_id === piece.item_id)
            return (
              <button
                key={starter.id}
                type="button"
                className={`ory-look-card${worn ? ' worn' : ''}`}
                onClick={() => onWearLook(starter)}
                aria-label={`Wear the ${starter.name} look`}
              >
                <span className="ory-look-swatches" aria-hidden>
                  {starter.items.slice(0, 4).map(piece => (
                    <i key={`${starter.id}-${piece.item_id}`} style={{ background: piece.color }} />
                  ))}
                </span>
                <span className="ory-look-copy">
                  <strong>{starter.name}</strong>
                  <small>{starter.note}</small>
                </span>
                <em>{worn ? 'Worn ✓' : 'Wear look'}</em>
              </button>
            )
          })}
        </div>
      </section>

      <section className="ory-wardrobe-group" aria-label="Saved looks">
        <div className="ory-starter-head">
          <h3>Saved looks</h3>
          <small>Complete looks you saved — wearing one updates your shared avatar everywhere</small>
        </div>
        {savedLookNote && <p className="ory-note" role="status">{savedLookNote}</p>}
        <div className="ory-row">
          <label className="ory-settings-row"><span>Look name</span>
            <input value={savedLookName} onChange={event => setSavedLookName(event.target.value)} maxLength={60} disabled={!look?.items.length} />
          </label>
          <button
            type="button" className="ory-btn ory-btn--ghost"
            disabled={savingLook || !look?.items.length || !savedLookName.trim()}
            onClick={() => void saveCurrentLook()}
          >
            {savingLook ? 'Saving…' : 'Save current look'}
          </button>
        </div>
        {!look?.items.length && (
          <p className="ory-note">Select a garment to save a look.</p>
        )}
        {savedLooks.length ? (
          <div className="ory-look-grid">
            {savedLooks.map(saved => {
              const candidate = lookFromSaved(saved)
              const worn = candidate.items.length > 0 && candidate.items.every(piece => wornFor(look, piece.slot)?.item_id === piece.item_id)
              return (
                <div key={saved.look_id} role="group" aria-label={`Saved look ${saved.name}`} className={`ory-look-card${worn ? ' worn' : ''}`}>
                  <span className="ory-look-copy">
                    <strong>{saved.name}</strong>
                    <small>{candidate.items.length} piece{candidate.items.length === 1 ? '' : 's'} · Garment: {candidate.items.map(piece => piece.name).slice(0, 3).join(', ')}</small>
                  </span>
                  <span className="ory-row">
                    <button
                      type="button" className="ory-btn ory-btn--primary"
                      aria-label={`Wear the ${saved.name} look`}
                      onClick={() => onWearLook(candidate)}
                    >
                      {worn ? 'Worn ✓' : 'Wear look'}
                    </button>
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      aria-label={`Delete look ${saved.name}`}
                      onClick={() => void deleteSavedLook(saved.look_id)}
                    >
                      Delete
                    </button>
                  </span>
                </div>
              )
            })}
          </div>
        ) : (
          <p className="ory-note">No saved looks yet — wear something you love, name it above, and save it here.</p>
        )}
      </section>

      <div className="ory-chip-row ory-filter-row">
        <button type="button" className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>All</button>
        {availableSlots.map(slot => (
          <button key={slot} type="button" className={filter === slot ? 'active' : ''} onClick={() => setFilter(slot)}>{SLOT_LABEL[slot]}</button>
        ))}
        {paletteTags.length > 0 && (
          <button
            type="button"
            className={paletteOnly ? 'active' : ''}
            onClick={() => setPaletteOnly(value => !value)}
            aria-pressed={paletteOnly}
            title={`Show only pieces in your ${paletteLabel ?? 'colour season'} palette`}
          >
            ◐ In my palette
          </button>
        )}
      </div>
      {paletteOnly && grouped.length === 0 && (
        <p className="ory-note" role="status">No pieces match your {paletteLabel ?? 'season'} palette yet — clear the filter to see everything.</p>
      )}

      <div className="ory-row">
        <label className="ory-settings-row">
          <span>Sort</span>
          <select value={sortMode} onChange={event => setSortMode(event.target.value as typeof sortMode)} aria-label="Sort wardrobe">
            <option value="category">By category</option>
            <option value="colour">By colour</option>
            <option value="name">By name</option>
          </select>
        </label>
        <label className="ory-btn ory-btn--ghost">
          {scanBusy ? 'Scanning…' : 'Add from photo'}
          <input
            type="file" accept="image/*" hidden aria-label="Add garment from photo"
            onChange={event => { onScanFile(event.target.files?.[0]); event.target.value = '' }}
          />
        </label>
      </div>
      {scanNote && <p className="ory-note" role="status">{scanNote}</p>}
      <p className="ory-note">Photo scan classifies fabric/colour with WYA and files the piece in your one wardrobe. The photo itself is not stored by the gateway.</p>

      {loading && <p className="ory-note">Opening your wardrobe…</p>}
      {error && <p className="ory-error" role="alert">{error} The starter capsule below still works.</p>}
      {!loading && !error && items.length === 0 && (
        <div className="ory-empty-wardrobe">
          <p><strong>Your WYA wardrobe is empty.</strong></p>
          <p className="ory-note">Buy a piece in the Lane shop and it will be added here automatically. The authored starter capsule above is always available.</p>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-btn--primary" onClick={onOpenShop}>Visit the shop</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={onOpenMirror}>Open the mirror</button>
          </div>
        </div>
      )}

      {groups.map(([slot, rows]) => (
        <section key={slot} className="ory-wardrobe-group">
          <h3>{SLOT_LABEL[slot]}</h3>
          <div className="ory-garment-grid">
            {rows.map(({ item, slot: rowSlot, color }) => {
              const wornId = wornFor(look, rowSlot)?.item_id
              const worn = wornId === item.item_id || wornId === item.mall_product_id
              const editable = isWyaItem(item)
              const busy = manageBusyId === item.item_id
              // Unified inventory is the ownership authority: a mall/velaris
              // piece the record no longer holds (e.g. gifted away) cannot
              // be worn even if a stale wardrobe row still lists it.
              const unifiedRef = item.mall_product_id
                ? `mall:${item.mall_product_id}`
                : item.item_id.startsWith('mall:') ? item.item_id : null
              const notOwnedUnified = Boolean(
                inventory.ownedItemsLoaded && unifiedRef
                && !inventory.ownedItems.some(row => row.item_id === unifiedRef && (row.quantity || 0) > 0),
              )
              return (
                <article key={item.item_id} className={`ory-garment-card${worn ? ' worn' : ''}`}>
                  <button
                    type="button"
                    className={`ory-garment${worn ? ' worn' : ''}`}
                    onClick={() => wear(item, rowSlot, color)}
                    disabled={notOwnedUnified}
                    aria-label={notOwnedUnified ? `${item.name ?? rowSlot} is no longer owned` : `Wear ${item.name ?? rowSlot}`}
                  >
                    <GarmentTile color={color} name={item.name ?? SLOT_LABEL[rowSlot]} />
                    <span>
                      <strong>{item.name ?? SLOT_LABEL[rowSlot]}{isInPalette(color, paletteTags) && <i className="ory-garment-palette-dot" title="In your colour-season palette" aria-label="In your colour-season palette" />}</strong>
                      <small>{item.brand || (item.source === 'mall_purchase' ? 'ORVYNE Mall' : 'WYA wardrobe')}{item.fabric ? ` · ${item.fabric}` : ''}</small>
                    </span>
                    <em>{worn ? 'Worn ✓' : notOwnedUnified ? 'Not owned' : 'Wear'}</em>
                  </button>
                  <span className="ory-row">
                    <button type="button" className="ory-btn ory-btn--ghost"
                      onClick={() => onTryPiece?.(pieceFor(item, rowSlot, color))}>
                      Fit it
                    </button>
                    {editable && (
                      <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                        onClick={() => editingId === item.item_id ? setEditingId(null) : startEdit(item)}>
                        {editingId === item.item_id ? 'Close' : 'Edit'}
                      </button>
                    )}
                    {editable && (confirmDeleteId === item.item_id ? (
                      <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                        onClick={() => void removeItem(item)}>
                        {busy ? 'Removing…' : 'Confirm delete'}
                      </button>
                    ) : (
                      <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                        onClick={() => { setConfirmDeleteId(item.item_id); setEditingId(null) }}>
                        Delete
                      </button>
                    ))}
                  </span>
                  {editingId === item.item_id && (
                    <form className="ory-edit-form" onSubmit={event => { event.preventDefault(); void saveEdit(item) }}>
                      <label className="ory-settings-row"><span>Name</span>
                        <input value={editDraft.name} onChange={e => setEditDraft(d => ({ ...d, name: e.target.value }))} aria-label="Name" />
                      </label>
                      <label className="ory-settings-row"><span>Category</span>
                        <input value={editDraft.category} onChange={e => setEditDraft(d => ({ ...d, category: e.target.value }))} aria-label="Category" />
                      </label>
                      <label className="ory-settings-row"><span>Colour</span>
                        <input value={editDraft.color} onChange={e => setEditDraft(d => ({ ...d, color: e.target.value }))} aria-label="Colour" />
                      </label>
                      <label className="ory-settings-row"><span>Fabric</span>
                        <input value={editDraft.fabric} onChange={e => setEditDraft(d => ({ ...d, fabric: e.target.value }))} aria-label="Fabric" />
                      </label>
                      <button type="submit" className="ory-btn ory-btn--primary" disabled={busy}>
                        {busy ? 'Saving…' : 'Save'}
                      </button>
                    </form>
                  )}
                </article>
              )
            })}
          </div>
        </section>
      ))}

      <p className="ory-note">Changes save to your avatar and stay after reload. No body type is ever scored or stored.</p>
    </div>
  )
}


export function TryOnPanel({
  look, preview, onTry, onClearPreview, onWearPreview, onBought, onOpenShop, onOpenWardrobe, avatarBuild,
}: {
  look: Look | null
  preview: Look | null
  onTry: (piece: LookItem) => void
  onClearPreview: () => void
  onWearPreview: () => void
  onBought: () => void
  onOpenShop: () => void
  onOpenWardrobe: () => void
  avatarBuild?: number
}) {
  const runtime = useGameRuntime()
  const inventory = useGameState().inventory
  const catalog = inventory.mallCatalog
  const owned = inventory.ownedMall
  const loading = inventory.mallLoading
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [fitSize, setFitSize] = useState('M')
  const [easePref, setEasePref] = useState('regular')
  const [fitReport, setFitReport] = useState<FitReport | null>(null)
  const [fitError, setFitError] = useState('')
  const [compareLooks, setCompareLooks] = useState<FittedCompareLook[]>([])

  useEffect(() => {
    void runtime.services.wya.loadMall().catch(() => undefined)
  }, [runtime])

  const rows = useMemo(() => catalog
    .map((product, index) => ({
      product,
      slot: slotFor(product.subcategory) ?? slotFor(product.category),
      color: colorOf(product.colors?.[0], index),
    }))
    .filter((row): row is { product: MallProduct; slot: Slot; color: string } => Boolean(row.slot)
      && (['clothing', 'footwear', 'accessories', 'jewellery'].includes(row.product.category) || ['tryon', 'avatar', 'velaris'].includes(row.product.destination)))
    .sort((a, b) => a.product.price - b.product.price), [catalog])

  const effective = preview ?? look
  const previewPiece = preview?.items[preview.items.length - 1] ?? null

  const requestFit = (piece: LookItem, size: string, ease: string) => {
    setFitError('')
    runtime.services.tryon.loadFitReport({
      garment: { category: piece.category, fabric: piece.fabric, size, name: piece.name },
      avatar: { build: avatarBuild },
      size,
      easePreference: ease,
    }).then(report => {
      setFitReport(report)
      // Feed the report back into the previewed piece so the 3D drape on the
      // shared avatar uses this size's ease and this fabric's cloth preset.
      onTry({ ...piece, size: report.size, ease: report.ease_metres, fabric: report.fabric.fabric })
    }).catch(() => {
      setFitReport(null)
      setFitError('Fit report unavailable right now — the preview still shows on your avatar.')
    })
  }

  const tryOn = (product: MallProduct, slot: Slot, color: string) => {
    setError('')
    setMessage('')
    onTry({
      slot,
      category: product.subcategory || product.category,
      item_id: product.id,
      name: product.name,
      color,
      image_url: product.image || undefined,
      source: product.destination === 'velaris' ? 'velaris' : 'tryon',
      metadata: product.destination === 'velaris' ? { mall_product_id: product.id } : undefined,
    })
  }

  useEffect(() => {
    if (previewPiece) requestFit(previewPiece, previewPiece.size ?? fitSize, easePref)
    else setFitReport(null)
    // Only on preview-piece identity change; size/ease changes refetch explicitly.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewPiece?.item_id])

  const buy = async (product: MallProduct) => {
    setBusyId(product.id)
    setError('')
    setMessage('')
    try {
      const response = await runtime.services.wya.buyClothing(product)
      setMessage(response.replayed ? `${product.name} was already yours. Nothing was charged twice.` : `${product.name} bought — it is in your WYA wardrobe.`)
      onBought()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The purchase could not be completed. Nothing was charged.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="ory-tryon-panel">
      <p className="ory-lead">Virtual fitting (TryOn). Tap a garment to see it on your avatar in the trial room — previews never save. Buy puts the piece in your WYA wardrobe; wear it from there or right here.</p>
      {preview && (
        <div className="ory-tryon-preview" role="status">
          <span>Previewing: <strong>{preview.items.map(item => item.name).slice(-3).join(', ')}</strong></span>
          <span className="ory-row">
            <button type="button" className="ory-btn ory-btn--ghost" onClick={onClearPreview}>Remove preview</button>
            <button type="button" className="ory-btn ory-btn--primary" onClick={onWearPreview}>Wear this look</button>
          </span>
          {previewPiece && (
            <>
              <div className="ory-chip-row ory-filter-row" aria-label="Size">
                {(fitReport?.sizes ?? ['XS', 'S', 'M', 'L', 'XL']).map(size => (
                  <button key={size} type="button" className={fitSize === size ? 'active' : ''}
                    onClick={() => { setFitSize(size); requestFit(previewPiece, size, easePref) }}>
                    {size}
                  </button>
                ))}
              </div>
              <div className="ory-chip-row ory-filter-row" aria-label="Ease preference">
                {['close', 'regular', 'relaxed', 'oversized'].map(ease => (
                  <button key={ease} type="button" className={easePref === ease ? 'active' : ''}
                    onClick={() => { setEasePref(ease); requestFit(previewPiece, fitSize, ease) }}>
                    {ease}
                  </button>
                ))}
              </div>
              {fitReport && (
                <p className="ory-note">
                  Fit: <strong>{fitReport.verdict}</strong> · {fitReport.ease_cm.bust} cm ease at the bust ·
                  {' '}{fitReport.fabric.label} ({fitReport.fabric.fabric}) ·
                  suggested size {fitReport.suggested_size}.
                  {fitReport.warnings.length > 0 && <> {fitReport.warnings.join(' ')}</>}
                </p>
              )}
              {fitError && <p className="ory-note" role="alert">{fitError}</p>}
              {fitReport && (
                <button
                  type="button" className="ory-btn ory-btn--ghost"
                  onClick={() => setCompareLooks(prev => addFittedLook(prev, {
                    itemId: previewPiece.item_id,
                    name: previewPiece.name,
                    size: fitReport.size,
                    verdict: fitReport.verdict,
                    easeCmBust: fitReport.ease_cm.bust,
                    easePreference: easePref,
                    suggestedSize: fitReport.suggested_size,
                    warnings: fitReport.warnings,
                    color: previewPiece.color,
                  }))}
                >
                  Save fit to compare
                </button>
              )}
              {compareLooks.length > 0 && (
                <div aria-label="Compared fits">
                  <p className="ory-note">Compared fits, closest first:</p>
                  {rankFittedLooks(compareLooks).map((entry, index) => (
                    <p key={`${entry.itemId}-${entry.size}`} className="ory-note">
                      {index === 0 ? '★ Closest fit — ' : ''}
                      <strong>{entry.name}</strong> · size {entry.size} · {entry.verdict} · {entry.easeCmBust} cm ease
                      {entry.warnings.length > 0 && <> · {entry.warnings.join(' ')}</>}
                      {' '}
                      <button
                        type="button" className="ory-btn ory-btn--ghost"
                        aria-label={`Remove ${entry.name} size ${entry.size} from compare`}
                        onClick={() => setCompareLooks(prev => removeFittedLook(prev, entry.itemId, entry.size))}
                      >
                        Remove
                      </button>
                    </p>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
      {loading && <p className="ory-note">Bringing the rails over…</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {message && <p className="ory-shop-message" role="status">{message}</p>}
      <div className="ory-shop-grid">
        {rows.map(({ product, slot, color }) => {
          const isOwned = Boolean(owned[product.id])
          const isPreviewed = effective?.items.some(item => item.item_id === product.id) && Boolean(preview)
          return (
            <article key={product.id} className={`ory-shop-card${isOwned ? ' owned' : ''}`}>
              <GarmentTile color={color} name={product.name} />
              <div className="ory-shop-copy">
                <small>{product.storeId.replace('mall-', '').replace('-', ' ')} · {product.subcategory || product.category}</small>
                <h3>{product.name}</h3>
                <p>{product.description}</p>
                <div className="ory-shop-buy">
                  <strong>⛁ {product.price}</strong>
                  <span className="ory-row">
                    <button
                      type="button"
                      className="ory-btn ory-btn--ghost"
                      disabled={isPreviewed}
                      onClick={() => tryOn(product, slot, color)}
                    >
                      {isPreviewed ? 'Previewing ✓' : 'Try on'}
                    </button>
                    <button
                      type="button"
                      className="ory-btn ory-btn--primary"
                      disabled={isOwned || busyId !== null}
                      onClick={() => void buy(product)}
                    >
                      {isOwned ? 'Owned ✓' : busyId === product.id ? 'Buying…' : 'Buy'}
                    </button>
                  </span>
                </div>
              </div>
            </article>
          )
        })}
      </div>
      <div className="ory-row">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onOpenShop}>Full shop catalogue</button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onOpenWardrobe}>Open wardrobe</button>
      </div>
      <p className="ory-note">Fitting previews live only on your avatar here in the trial room. Nothing is stored or charged until you buy, and buys land in WYA — the one wardrobe.</p>
    </div>
  )
}

export function ShopPanel({
  wallet, reloadKey, onBought, onOpenWardrobe,
}: {
  wallet: { credits: number; currency: string } | null
  reloadKey: number
  onBought: () => void
  onOpenWardrobe: () => void
}) {
  const runtime = useGameRuntime()
  const inventory = useGameState().inventory
  const catalog = inventory.mallCatalog
  const owned = inventory.ownedMall
  const loading = inventory.mallLoading
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [category, setCategory] = useState<string>('all')

  useEffect(() => {
    setError('')
    void runtime.services.wya.loadMall(true)
      .then(() => {
        const err = runtime.getState().inventory.mallError
        if (err) setError(err)
      })
  }, [reloadKey, runtime])

  const categories = useMemo(() => {
    const set = new Set<string>()
    for (const product of catalog) if (product.category) set.add(product.category)
    return [...set]
  }, [catalog])

  const rows = useMemo(() => {
    const wearables = catalog.filter(product => ['clothing', 'footwear', 'accessories', 'jewellery'].includes(product.category) || ['tryon', 'avatar', 'velaris'].includes(product.destination))
    return wearables
      .filter(product => category === 'all' || product.category === category)
      .sort((a, b) => a.price - b.price)
  }, [catalog, category])

  const buy = async (product: MallProduct) => {
    setBusyId(product.id)
    setError('')
    setMessage('')
    try {
      const response = await runtime.services.wya.buyClothing(product)
      setMessage(response.replayed ? `${product.name} was already yours. Nothing was charged twice.` : `${product.name} is in your WYA wardrobe.`)
      onBought()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The purchase could not be completed. Nothing was charged.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="ory-shop-panel">
      <div className="ory-wallet-big"><span>⛁</span><strong>{wallet?.credits ?? 0}</strong><small>{wallet?.currency ?? 'ORV'}</small></div>
      <div className="ory-shop-head">
        <p className="ory-lead">The Lane Boutique buys one piece at a time. Try it on first at the mirror; buying puts it straight into your WYA wardrobe.</p>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onOpenWardrobe}>Open wardrobe</button>
      </div>
      <div className="ory-chip-row ory-filter-row">
        <button type="button" className={category === 'all' ? 'active' : ''} onClick={() => setCategory('all')}>All</button>
        {categories.map(row => <button key={row} type="button" className={category === row ? 'active' : ''} onClick={() => setCategory(row)}>{row}</button>)}
      </div>
      {loading && <p className="ory-note">Opening the shutters…</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {message && <p className="ory-shop-message" role="status">{message}</p>}
      <div className="ory-shop-grid">
        {rows.map((product, index) => {
          const isOwned = inventory.ownedItemsLoaded
            ? inventory.ownedItems.some(row => row.item_id === `mall:${product.id}` && (row.quantity || 0) > 0)
            : Boolean(owned[product.id])
          const color = colorOf(product.colors?.[0], index)
          const affordable = (wallet?.credits ?? 0) >= product.price
          return (
            <article key={product.id} className={`ory-shop-card${isOwned ? ' owned' : ''}`}>
              <GarmentTile color={color} name={product.name} />
              <div className="ory-shop-copy">
                <small>{product.storeId.replace('mall-', '').replace('-', ' ')} · {product.subcategory || product.category}</small>
                <h3>{product.name}</h3>
                <p>{product.description}</p>
                <div className="ory-shop-buy">
                  <strong>⛁ {product.price}</strong>
                  <button
                    type="button"
                    className="ory-btn ory-btn--primary"
                    disabled={isOwned || busyId !== null || !affordable || product.stock < 1}
                    onClick={() => void buy(product)}
                  >
                    {isOwned ? 'Owned ✓' : busyId === product.id ? 'Buying…' : !affordable ? 'Need credits' : product.stock < 1 ? 'Sold out' : 'Buy'}
                  </button>
                </div>
              </div>
            </article>
          )
        })}
      </div>
      <p className="ory-note">Authored catalogue only — including the priced VELARIS jewellery pieces. Clothing buys land in your WYA wardrobe; jewellery buys land in your wardrobe inventory, ready to wear.</p>
    </div>
  )
}

const BOND_KEY = 'ory-bonds-v1'

export function FriendsPanel({ hour, onSay }: { hour: number; onSay: (line: string) => void }) {
  const [bonds, setBonds] = useState<Record<string, number>>(() => {
    try {
      const raw = globalThis.localStorage?.getItem(BOND_KEY)
      return raw ? JSON.parse(raw) as Record<string, number> : {}
    } catch {
      return {}
    }
  })
  const [notice, setNotice] = useState('')

  const hangOut = (name: string, line: string) => {
    setBonds(prev => {
      const next = { ...prev, [name]: Math.min(5, (prev[name] ?? 0) + 1) }
      try { globalThis.localStorage?.setItem(BOND_KEY, JSON.stringify(next)) } catch { /* session only */ }
      return next
    })
    const message = `${name}: “${line}”`
    setNotice(message)
    onSay(message)
  }

  return (
    <div className="ory-friends-panel">
      <p className="ory-lead">The Lane is full of people with their own day. Say hello, hear what they are doing, and build a small neighbourhood bond.</p>
      {notice && <p className="ory-shop-message" role="status">{notice}</p>}
      <div className="ory-friend-list">
        {LANE_NPCS.map(npc => {
          const place = placeAt(npc, hour)
          const line = lineAt(npc, hour)
          const bond = bonds[npc.name] ?? 0
          const color = `#${npc.primary.toString(16).padStart(6, '0')}`
          return (
            <article key={npc.id} className="ory-friend">
              <span className="ory-friend-dot" style={{ background: color }} aria-hidden>{npc.name.slice(0, 1)}</span>
              <div className="ory-friend-copy">
                <strong>{npc.name}</strong>
                <small>{npc.role} · {place.label}</small>
                <p>“{line}”</p>
                <div className="ory-bonds" aria-label={`${npc.name} bond ${bond} of 5`}>
                  <span>{'♥'.repeat(bond)}{'♡'.repeat(5 - bond)}</span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => hangOut(npc.name, line)}>Hang out</button>
                </div>
              </div>
            </article>
          )
        })}
      </div>
      <p className="ory-note">Bonds are kept on this device for now. Persistent friendships and visits arrive with the social system; nothing here pretends to be a live multiplayer session.</p>
    </div>
  )
}
