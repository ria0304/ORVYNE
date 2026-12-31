import { useCallback, useEffect, useMemo, useState } from 'react'
import type { BodyPreset, BodyProfile, FashionBrand, FashionCollection, FashionStudioState, FitReport, MallProduct, MyBoutiques, PlayerBoutique, ProductionOrder, RecommendedOutfit, SupplyCatalogueEntry, SupplyOrder, WardrobeItem, WearHistoryEntry } from '../net/fashionApi'
import { ProductionPanel } from "./panels/ProductionPanel"
import { useGameRuntime, useGameState } from '../runtime/useGameRuntime'
import { hueOf } from './smartMirrorMath'
import { addFittedLook, rankFittedLooks, removeFittedLook, type FittedCompareLook } from '../../lib/tryOnCompare'
import { isInPalette } from '../../lib/styleFeatures'
import type { Look, LookItem } from '../state/types'
import { STARTER_LOOKS } from '../state/mission'
import { withManualAvatarSpec } from '../../lib/avatarModel'
import { LANE_NPCS, lineAt, placeAt } from '../world/npcSchedule'
import { api } from '../../lib/api'
import type { NpcBusinessRow, NpcSocialBond } from '../net/npcLifeApi'
import { ownerSharePercent, parsePartnerShare, parsePriceMultiplier, parseSupplyQuantity, partnerRoleLabel } from '../../lib/boutiqueBusiness'
import { bodySpecPatchFromMeasurements, measurementDraft, measurementPatch } from '../../lib/bodyMeasurements'
import { npcBusinessSubtitle, parsePatronageAmount } from '../../lib/npcBusiness'
import { bondHearts, bondLabel, latestMilestoneLabel } from '../../lib/npcBonds'
import { TryOnStudioEmbed } from './TryOnStudioEmbed'

type Slot = LookItem['slot']

const SLOT_FOR: Record<string, Slot> = {
  top: 'top', tops: 'top', shirt: 'top', shirts: 'top', blouse: 'top', sweater: 'top', knit: 'top', knitwear: 'top', tshirt: 'top', 't-shirt': 'top',
  bottom: 'bottom', bottoms: 'bottom', pants: 'bottom', trousers: 'bottom', jeans: 'bottom', skirt: 'bottom', skirts: 'bottom', shorts: 'bottom',
  outer: 'outer', outerwear: 'outer', jacket: 'outer', jackets: 'outer', coat: 'outer', coats: 'outer', blazer: 'outer', cardigan: 'outer',
  dress: 'dress', dresses: 'dress', gown: 'dress', jumpsuit: 'dress',
  shoes: 'shoes', footwear: 'shoes', boots: 'shoes', heels: 'shoes', sneakers: 'shoes', loafers: 'shoes',
  bag: 'bag', bags: 'bag', handbag: 'bag',
  necklace: 'necklace', earrings: 'earrings', ring: 'ring', bracelet: 'bracelet', watch: 'watch', jewellery: 'necklace', jewelry: 'necklace',
  accessories: 'bag',
}

const SLOT_LABEL: Record<Slot, string> = {
  top: 'Top', outer: 'Outerwear', dress: 'Dress', bottom: 'Bottom', shoes: 'Shoes',
  bag: 'Bag', necklace: 'Necklace', ring: 'Ring', earrings: 'Earrings', bracelet: 'Bracelet', watch: 'Watch',
}

const slotFor = (category = ''): Slot | null => SLOT_FOR[category.toLowerCase().trim()] ?? null

const CATEGORY_ORDER = ['top', 'bottom', 'dress', 'outer', 'shoes', 'bag', 'necklace', 'earrings', 'ring', 'bracelet', 'watch']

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
  const [savedLooks, setSavedLooks] = useState<Array<{ look_id: string; name: string; items: Array<Record<string, unknown>>; meta?: Record<string, unknown> }>>([])
  const [savedLookName, setSavedLookName] = useState('')
  const [savedLookTags, setSavedLookTags] = useState('')
  const [savedLookNote, setSavedLookNote] = useState('')
  const [savingLook, setSavingLook] = useState(false)
  const [search, setSearch] = useState('')
  const [favouritesOnly, setFavouritesOnly] = useState(false)
  const [tagFilter, setTagFilter] = useState<string | null>(null)
  const [brandFilter, setBrandFilter] = useState<string | null>(null)
  const [occasionFilter, setOccasionFilter] = useState<string | null>(null)
  const [seasonFilter, setSeasonFilter] = useState<string | null>(null)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [sharingId, setSharingId] = useState<string | null>(null)
  const [shareTarget, setShareTarget] = useState('')
  const [brands, setBrands] = useState<FashionBrand[]>([])
  const [brandQuery, setBrandQuery] = useState('')
  const [brandBusy, setBrandBusy] = useState(false)
  const [brandNote, setBrandNote] = useState('')
  const [brandName, setBrandName] = useState('')
  const [brandAesthetic, setBrandAesthetic] = useState('')
  const [openBrandId, setOpenBrandId] = useState<string | null>(null)
  const [brandCollections, setBrandCollections] = useState<FashionCollection[]>([])
  const [collectionTitle, setCollectionTitle] = useState('')
  const [wearHistory, setWearHistory] = useState<WearHistoryEntry[]>([])
  const [recommendations, setRecommendations] = useState<RecommendedOutfit[]>([])
  const [recommendBusy, setRecommendBusy] = useState(false)
  const [recommendNote, setRecommendNote] = useState('')
  const [metaBusyId, setMetaBusyId] = useState<string | null>(null)
  const [customizingId, setCustomizingId] = useState<string | null>(null)
  const [customDraft, setCustomDraft] = useState({ color: '', material: '', pattern: '', print: '', notes: '', tags: '', occasions: '', seasons: '' })

  const loadSavedLooks = () => {
    api<{ looks?: Array<{ look_id: string; name: string; items?: Array<Record<string, unknown>>; meta?: Record<string, unknown> }> }>('/api/integrate/looks')
      .then(res => setSavedLooks((res.looks ?? []).map(entry => ({ look_id: entry.look_id, name: entry.name, items: entry.items ?? [], meta: entry.meta ?? {} }))))
      .catch(() => setSavedLooks([]))
  }

  useEffect(() => { loadSavedLooks() }, [reloadKey])

  useEffect(() => {
    runtime.services.wya.loadWearHistory()
      .then(setWearHistory)
      .catch(() => setWearHistory([]))
  }, [reloadKey, runtime])

  useEffect(() => {
    runtime.gateway.fashion.listBrands('', false)
      .then(setBrands)
      .catch(() => setBrands([]))
  }, [runtime])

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

  const allTags = useMemo(
    () => [...new Set(items.flatMap(item => item.meta?.tags ?? []))].sort((a, b) => a.localeCompare(b)),
    [items],
  )
  const allBrands = useMemo(
    () => [...new Set(items.map(item => item.brand).filter((brand): brand is string => Boolean(brand)))].sort((a, b) => a.localeCompare(b)),
    [items],
  )
  const allOccasions = useMemo(
    () => [...new Set(items.flatMap(item => item.meta?.occasions ?? []))].sort((a, b) => a.localeCompare(b)),
    [items],
  )
  const allSeasons = useMemo(
    () => [...new Set(items.flatMap(item => item.meta?.seasons ?? []))].sort((a, b) => a.localeCompare(b)),
    [items],
  )

  const grouped = useMemo(() => {
    const query = search.trim().toLowerCase()
    const rows = items
      .map((item, index) => ({ item, slot: slotFor(item.category), color: colorOf(item.color, index) }))
      .filter((row): row is { item: WardrobeItem; slot: Slot; color: string } => Boolean(row.slot))
      .filter(row => filter === 'all' || row.slot === filter)
      .filter(row => !paletteOnly || isInPalette(row.color, paletteTags))
      .filter(row => !favouritesOnly || row.item.meta?.favorite)
      .filter(row => !tagFilter || (row.item.meta?.tags ?? []).includes(tagFilter))
      .filter(row => !brandFilter || row.item.brand === brandFilter)
      .filter(row => !occasionFilter || (row.item.meta?.occasions ?? []).includes(occasionFilter))
      .filter(row => !seasonFilter || (row.item.meta?.seasons ?? []).includes(seasonFilter))
      .filter(row => {
        if (!query) return true
        return [
          row.item.name, row.item.brand, row.item.category, row.item.color, row.item.fabric,
          ...(row.item.meta?.tags ?? []),
        ].join(' ').toLowerCase().includes(query)
      })
    if (sortMode === 'colour') {
      rows.sort((a, b) => hueOf(a.color) - hueOf(b.color) || (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    } else if (sortMode === 'name') {
      rows.sort((a, b) => (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    } else {
      rows.sort((a, b) => CATEGORY_ORDER.indexOf(a.slot) - CATEGORY_ORDER.indexOf(b.slot) || (a.item.name ?? '').localeCompare(b.item.name ?? ''))
    }
    return rows
  }, [items, filter, sortMode, paletteOnly, paletteTags, favouritesOnly, tagFilter, brandFilter, occasionFilter, seasonFilter, search])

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

  const toggleFavourite = async (item: WardrobeItem) => {
    setMetaBusyId(item.item_id)
    try {
      await runtime.services.wya.updateWardrobeMeta(item.item_id, { favorite: !(item.meta?.favorite) })
      void runtime.services.wya.loadWardrobe(true)
    } catch (err) {
      setScanNote(err instanceof Error ? err.message : 'That favourite could not be saved.')
    } finally {
      setMetaBusyId(null)
    }
  }

  const startCustomise = (item: WardrobeItem) => {
    const custom = (item.meta?.customization ?? {}) as Record<string, unknown>
    const text = (value: unknown) => typeof value === 'string' ? value : ''
    setCustomizingId(item.item_id)
    setEditingId(null)
    setCustomDraft({
      color: text(custom.color),
      material: text(custom.material),
      pattern: text(custom.pattern),
      print: text(custom.print),
      notes: item.meta?.notes ?? '',
      tags: (item.meta?.tags ?? []).join(', '),
      occasions: (item.meta?.occasions ?? []).join(', '),
      seasons: (item.meta?.seasons ?? []).join(', '),
    })
  }

  const splitLabels = (value: string): string[] =>
    value.split(',').map(part => part.trim()).filter(Boolean)

  const saveCustomise = async (item: WardrobeItem) => {
    setMetaBusyId(item.item_id)
    try {
      const customization = Object.fromEntries(
        Object.entries({
          color: customDraft.color.trim(),
          material: customDraft.material.trim(),
          pattern: customDraft.pattern.trim(),
          print: customDraft.print.trim(),
        }).filter(([, value]) => value),
      )
      await runtime.services.wya.updateWardrobeMeta(item.item_id, {
        customization,
        notes: customDraft.notes.trim(),
        tags: splitLabels(customDraft.tags),
        occasions: splitLabels(customDraft.occasions),
        seasons: splitLabels(customDraft.seasons),
      })
      setCustomizingId(null)
      setScanNote(`“${item.name || 'Piece'}” customised. Your design overlay is saved; the original garment is untouched.`)
      void runtime.services.wya.loadWardrobe(true)
    } catch (err) {
      setScanNote(err instanceof Error ? err.message : 'That customisation could not be saved.')
    } finally {
      setMetaBusyId(null)
    }
  }

  const suggestOutfits = async () => {
    setRecommendBusy(true)
    setRecommendNote('')
    try {
      const next = await runtime.services.wya.recommendOutfits()
      setRecommendations(next)
      if (!next.length) setRecommendNote('No suggestions yet — add a few more pieces to your WYA wardrobe.')
    } catch (err) {
      setRecommendNote(err instanceof Error ? err.message : 'Outfit suggestions are unavailable right now.')
    } finally {
      setRecommendBusy(false)
    }
  }

  const wearRecommendation = (outfit: RecommendedOutfit) => {
    const pieces: LookItem[] = (outfit.items ?? []).flatMap((raw, index) => {
      const slot = slotFor(String(raw.category ?? raw.slot ?? ''))
      const itemId = String(raw.item_id ?? raw.id ?? '')
      if (!slot || !itemId) return []
      return [{
        slot,
        category: String(raw.category ?? slot),
        item_id: itemId,
        name: String(raw.name ?? itemId),
        color: colorOf(typeof raw.color === 'string' ? raw.color : undefined, index),
      }]
    })
    if (!pieces.length) {
      setRecommendNote('That suggestion could not be mapped to wearable pieces.')
      return
    }
    onWearLook({
      id: `suggested-${Date.now()}`,
      name: String(outfit.name ?? outfit.style ?? 'Suggested look'),
      note: 'Suggested from your wardrobe.',
      items: pieces,
    })
  }

  const renameSavedLook = async (lookId: string) => {
    const name = renameDraft.trim()
    if (!name) return
    try {
      await runtime.services.wya.updateLookMeta(lookId, { name })
      setRenamingId(null)
      setSavedLookNote('Look renamed.')
      loadSavedLooks()
    } catch (err) {
      setSavedLookNote(err instanceof Error ? err.message : 'That look could not be renamed.')
    }
  }

  const loadBrands = async (query = brandQuery, mine = false) => {
    setBrandBusy(true)
    setBrandNote('')
    try {
      setBrands(await runtime.gateway.fashion.listBrands(query, mine))
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'Fashion labels are unavailable right now.')
    } finally {
      setBrandBusy(false)
    }
  }

  const establishBrand = async () => {
    if (!brandName.trim()) return
    setBrandBusy(true)
    setBrandNote('')
    try {
      const brand = await runtime.gateway.fashion.createBrand({
        name: brandName.trim(),
        aesthetic: brandAesthetic.trim(),
        palette: [],
      })
      setBrandName('')
      setBrandAesthetic('')
      setBrands(prev => [brand, ...prev])
      setBrandNote(`“${brand.name}” is founded. Open its collections to start your first season.`)
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'That label could not be established.')
    } finally {
      setBrandBusy(false)
    }
  }

  const toggleBrandFollow = async (brand: FashionBrand) => {
    try {
      const next = await runtime.gateway.fashion.followBrand(brand.brand_id, !brand.following)
      setBrands(prev => prev.map(entry => entry.brand_id === next.brand_id ? next : entry))
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'That follow could not be saved.')
    }
  }

  const openBrand = async (brand: FashionBrand) => {
    if (openBrandId === brand.brand_id) {
      setOpenBrandId(null)
      return
    }
    setOpenBrandId(brand.brand_id)
    setBrandCollections([])
    try {
      setBrandCollections(await runtime.gateway.fashion.listCollections(brand.brand_id, Boolean(brand.my_role)))
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'That label\u2019s collections could not be opened.')
    }
  }

  const publishCollection = async (collection: FashionCollection) => {
    try {
      const next = await runtime.gateway.fashion.setCollectionStatus(collection.collection_id, 'published')
      setBrandCollections(prev => prev.map(entry => entry.collection_id === next.collection_id ? next : entry))
      setBrandNote(`“${next.title}” is published.`)
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'That collection could not be published.')
    }
  }

  const startCollection = async (brand: FashionBrand) => {
    if (!collectionTitle.trim()) return
    try {
      const created = await runtime.gateway.fashion.createCollection(brand.brand_id, {
        title: collectionTitle.trim(),
        looks: [],
      })
      setCollectionTitle('')
      setBrandCollections(prev => [created, ...prev])
      setBrandNote(`“${created.title}” drafted. Add looks from the wardrobe and publish when ready.`)
    } catch (err) {
      setBrandNote(err instanceof Error ? err.message : 'That collection could not be started.')
    }
  }

  const shareSavedLook = async (lookId: string) => {
    const target = shareTarget.trim()
    if (!target) return
    try {
      const result = await runtime.services.wya.shareLook(lookId, target)
      setSharingId(null)
      setShareTarget('')
      setSavedLookNote(result.replayed
        ? 'That look was already shared with this player.'
        : 'Look shared as a copy — the original stays yours.')
    } catch (err) {
      setSavedLookNote(err instanceof Error ? err.message : 'That look could not be shared.')
    }
  }

  const duplicateSavedLook = async (lookId: string) => {
    try {
      await runtime.services.wya.duplicateLook(lookId)
      setSavedLookNote('Look duplicated.')
      loadSavedLooks()
    } catch (err) {
      setSavedLookNote(err instanceof Error ? err.message : 'That look could not be duplicated.')
    }
  }

  const toggleSavedLookFavourite = async (lookId: string, favorite: boolean) => {
    try {
      await runtime.services.wya.updateLookMeta(lookId, { favorite: !favorite })
      loadSavedLooks()
    } catch (err) {
      setSavedLookNote(err instanceof Error ? err.message : 'That favourite could not be saved.')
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
          meta: {
            tags: savedLookTags.split(',').map(tag => tag.trim()).filter(Boolean),
          },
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
      setSavedLookTags('')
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
        <p className="ory-note">Jewellery slots — necklace, earrings, ring, bracelet, watch — sit over the Look. WYA is the one wardrobe; TryOn is fitting only.</p>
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
          <label className="ory-settings-row"><span>Tags</span>
            <input value={savedLookTags} onChange={event => setSavedLookTags(event.target.value)} placeholder="comma separated" maxLength={120} disabled={!look?.items.length} />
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
                    {Array.isArray(saved.meta?.tags) && saved.meta.tags.length > 0 && (
                      <small>Tags: {(saved.meta.tags as string[]).join(', ')}</small>
                    )}
                  </span>
                  {renamingId === saved.look_id && (
                    <span className="ory-row">
                      <input
                        value={renameDraft}
                        onChange={event => setRenameDraft(event.target.value)}
                        aria-label={`New name for ${saved.name}`}
                        maxLength={60}
                      />
                      <button type="button" className="ory-btn ory-btn--primary" onClick={() => void renameSavedLook(saved.look_id)}>
                        Save name
                      </button>
                      <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setRenamingId(null)}>
                        Cancel
                      </button>
                    </span>
                  )}
                  {sharingId === saved.look_id && (
                    <span className="ory-row">
                      <input
                        value={shareTarget}
                        onChange={event => setShareTarget(event.target.value)}
                        placeholder="Player user id"
                        aria-label={`Share ${saved.name} with a player`}
                        maxLength={64}
                      />
                      <button type="button" className="ory-btn ory-btn--primary" onClick={() => void shareSavedLook(saved.look_id)}>
                        Send
                      </button>
                      <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setSharingId(null)}>
                        Cancel
                      </button>
                    </span>
                  )}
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
                      aria-label={`${saved.meta?.favorite ? 'Unfavourite' : 'Favourite'} look ${saved.name}`}
                      aria-pressed={Boolean(saved.meta?.favorite)}
                      onClick={() => void toggleSavedLookFavourite(saved.look_id, Boolean(saved.meta?.favorite))}
                    >
                      {saved.meta?.favorite ? '★ Favourite' : '☆ Favourite'}
                    </button>
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      aria-label={`Rename look ${saved.name}`}
                      onClick={() => { setRenamingId(saved.look_id); setRenameDraft(saved.name) }}
                    >
                      Rename
                    </button>
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      aria-label={`Share look ${saved.name}`}
                      onClick={() => { setSharingId(saved.look_id); setShareTarget('') }}
                    >
                      Share
                    </button>
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      aria-label={`${compareIds.includes(saved.look_id) ? 'Stop comparing' : 'Compare'} look ${saved.name}`}
                      aria-pressed={compareIds.includes(saved.look_id)}
                      onClick={() => setCompareIds(prev =>
                        prev.includes(saved.look_id)
                          ? prev.filter(id => id !== saved.look_id)
                          : prev.length >= 2 ? prev : [...prev, saved.look_id],
                      )}
                    >
                      {compareIds.includes(saved.look_id) ? 'Comparing' : 'Compare'}
                    </button>
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      aria-label={`Duplicate look ${saved.name}`}
                      onClick={() => void duplicateSavedLook(saved.look_id)}
                    >
                      Duplicate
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
        {compareIds.length === 2 && (
          <div className="ory-look-grid" aria-label="Look comparison">
            {savedLooks.filter(entry => compareIds.includes(entry.look_id)).map(entry => {
              const candidate = lookFromSaved(entry)
              return (
                <div key={`compare-${entry.look_id}`} className="ory-look-card">
                  <span className="ory-look-copy">
                    <strong>{entry.name}</strong>
                    <small>{candidate.items.length} piece{candidate.items.length === 1 ? '' : 's'}</small>
                  </span>
                  <ul>
                    {candidate.items.map(piece => (
                      <li key={`${piece.slot}-${piece.item_id}`}>
                        <i style={{ display: 'inline-block', width: 10, height: 10, borderRadius: 3, background: piece.color, marginRight: 6 }} />
                        {piece.name} · {piece.category}
                      </li>
                    ))}
                  </ul>
                </div>
              )
            })}
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setCompareIds([])}>
              Clear comparison
            </button>
          </div>
        )}
      </section>

      <section className="ory-wardrobe-group" aria-label="Suggested outfits">
        <div className="ory-starter-head">
          <h3>Suggested outfits</h3>
          <small>Built from pieces you already own</small>
        </div>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" disabled={recommendBusy} onClick={() => void suggestOutfits()}>
            {recommendBusy ? 'Thinking…' : 'Suggest outfits'}
          </button>
        </div>
        {recommendNote && <p className="ory-note" role="status">{recommendNote}</p>}
        {recommendations.length > 0 && (
          <div className="ory-look-grid">
            {recommendations.map((outfit, index) => {
              const pieces = (outfit.items ?? [])
                .map(raw => String(raw.name ?? raw.item_id ?? raw.id ?? ''))
                .filter(Boolean)
              return (
                <div key={`${String(outfit.style ?? outfit.name ?? 'look')}-${index}`} className="ory-look-card">
                  <span className="ory-look-copy">
                    <strong>{String(outfit.name ?? outfit.style ?? `Suggestion ${index + 1}`)}</strong>
                    <small>{pieces.slice(0, 5).join(', ') || 'Pieces from your wardrobe'}</small>
                  </span>
                  <span className="ory-row">
                    <button type="button" className="ory-btn ory-btn--primary" onClick={() => wearRecommendation(outfit)}>
                      Wear suggestion
                    </button>
                  </span>
                </div>
              )
            })}
          </div>
        )}
      </section>

      <details className="ory-wardrobe-group" aria-label="Fashion labels">
        <summary className="ory-starter-head">
          <h3>Fashion labels</h3>
          <small>Player-owned houses, teams and collections</small>
        </summary>
        <div className="ory-row">
          <label className="ory-settings-row"><span>Find a label</span>
            <input value={brandQuery} onChange={event => setBrandQuery(event.target.value)} placeholder="Name or aesthetic" maxLength={80} />
          </label>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={brandBusy} onClick={() => void loadBrands()}>
            {brandBusy ? 'Searching…' : 'Search'}
          </button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={brandBusy} onClick={() => void loadBrands(brandQuery, true)}>
            My labels
          </button>
        </div>
        {brandNote && <p className="ory-note" role="status">{brandNote}</p>}
        <div className="ory-look-grid">
          {brands.map(brand => (
            <div key={brand.brand_id} className="ory-look-card">
              <span className="ory-look-copy">
                <strong>{brand.name}</strong>
                <small>{brand.tagline || brand.aesthetic || 'Independent label'} · {brand.followers} follower{brand.followers === 1 ? '' : 's'} · {brand.collection_count} collection{brand.collection_count === 1 ? '' : 's'}</small>
                {brand.palette.length > 0 && (
                  <span className="ory-style-swatches" aria-label={`${brand.name} palette`}>
                    {brand.palette.map(colour => <i key={colour} style={{ background: colour, width: 16, height: 16 }} title={colour} />)}
                  </span>
                )}
              </span>
              <span className="ory-row">
                {brand.my_role !== 'owner' && (
                  <button type="button" className="ory-btn ory-btn--ghost" aria-pressed={brand.following} onClick={() => void toggleBrandFollow(brand)}>
                    {brand.following ? 'Following' : 'Follow'}
                  </button>
                )}
                <button type="button" className="ory-btn ory-btn--ghost" aria-expanded={openBrandId === brand.brand_id} onClick={() => void openBrand(brand)}>
                  {openBrandId === brand.brand_id ? 'Close' : 'Collections'}
                </button>
              </span>
              {openBrandId === brand.brand_id && (
                <div>
                  {brandCollections.length === 0 && <p className="ory-note">No collections yet.</p>}
                  {brandCollections.map(collection => (
                    <p key={collection.collection_id} className="ory-note">
                      <strong>{collection.title}</strong> · {collection.season} {collection.year} · {collection.status}
                      {collection.status === 'draft' && (
                        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void publishCollection(collection)}>
                          Publish
                        </button>
                      )}
                    </p>
                  ))}
                  {brand.my_role && (
                    <span className="ory-row">
                      <input value={collectionTitle} onChange={event => setCollectionTitle(event.target.value)} placeholder="New collection title" maxLength={120} aria-label={`New collection for ${brand.name}`} />
                      <button type="button" className="ory-btn ory-btn--ghost" disabled={!collectionTitle.trim()} onClick={() => void startCollection(brand)}>
                        Start collection
                      </button>
                    </span>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
        <form className="ory-row" onSubmit={event => { event.preventDefault(); void establishBrand() }}>
          <label className="ory-settings-row"><span>Label name</span>
            <input value={brandName} onChange={event => setBrandName(event.target.value)} maxLength={80} />
          </label>
          <label className="ory-settings-row"><span>Aesthetic</span>
            <input value={brandAesthetic} onChange={event => setBrandAesthetic(event.target.value)} maxLength={80} />
          </label>
          <button type="submit" className="ory-btn ory-btn--primary" disabled={brandBusy || !brandName.trim()}>
            Establish a label
          </button>
        </form>
      </details>

      <div className="ory-chip-row ory-filter-row">
        <button type="button" className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>All</button>
        {availableSlots.map(slot => (
          <button key={slot} type="button" className={filter === slot ? 'active' : ''} onClick={() => setFilter(slot)}>{SLOT_LABEL[slot]}</button>
        ))}
        <button
          type="button"
          className={favouritesOnly ? 'active' : ''}
          onClick={() => setFavouritesOnly(value => !value)}
          aria-pressed={favouritesOnly}
        >
          ★ Favourites
        </button>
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
      {(allTags.length > 0 || allBrands.length > 0 || allOccasions.length > 0 || allSeasons.length > 0 || search) && (
        <div className="ory-chip-row ory-filter-row" aria-label="Wardrobe search and tags">
          <label className="ory-settings-row">
            <span>Search</span>
            <input value={search} onChange={event => setSearch(event.target.value)} placeholder="Name, brand, colour, tag" aria-label="Search wardrobe" />
          </label>
          {allTags.map(tag => (
            <button
              key={`tag-${tag}`}
              type="button"
              className={tagFilter === tag ? 'active' : ''}
              onClick={() => setTagFilter(current => current === tag ? null : tag)}
              aria-pressed={tagFilter === tag}
            >
              #{tag}
            </button>
          ))}
          {allBrands.map(brand => (
            <button
              key={`brand-${brand}`}
              type="button"
              className={brandFilter === brand ? 'active' : ''}
              onClick={() => setBrandFilter(current => current === brand ? null : brand)}
              aria-pressed={brandFilter === brand}
              title="Filter by brand"
            >
              {brand}
            </button>
          ))}
          {allOccasions.map(occasion => (
            <button
              key={`occasion-${occasion}`}
              type="button"
              className={occasionFilter === occasion ? 'active' : ''}
              onClick={() => setOccasionFilter(current => current === occasion ? null : occasion)}
              aria-pressed={occasionFilter === occasion}
              title="Filter by occasion"
            >
              {occasion}
            </button>
          ))}
          {allSeasons.map(season => (
            <button
              key={`season-${season}`}
              type="button"
              className={seasonFilter === season ? 'active' : ''}
              onClick={() => setSeasonFilter(current => current === season ? null : season)}
              aria-pressed={seasonFilter === season}
              title="Filter by season"
            >
              {season}
            </button>
          ))}
        </div>
      )}
      {wearHistory.length > 0 && (
        <section className="ory-wardrobe-group" aria-label="Recently worn">
          <h3>Recently worn</h3>
          <div className="ory-chip-row ory-filter-row">
            {wearHistory.slice(0, 8).map(entry => {
              const piece = items.find(item => item.item_id === entry.item_id)
              return (
                <span key={entry.item_id} className="ory-note">
                  {piece?.name ?? entry.item_id} ×{entry.count}
                </span>
              )
            })}
          </div>
        </section>
      )}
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
                      {item.meta && item.meta.tags.length > 0 && <small>{item.meta.tags.map(tag => `#${tag}`).join(' ')}</small>}
                    </span>
                    <em>{worn ? 'Worn ✓' : notOwnedUnified ? 'Not owned' : 'Wear'}</em>
                  </button>
                  <span className="ory-row">
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={metaBusyId === item.item_id}
                      aria-pressed={Boolean(item.meta?.favorite)}
                      aria-label={`${item.meta?.favorite ? 'Unfavourite' : 'Favourite'} ${item.name ?? rowSlot}`}
                      onClick={() => void toggleFavourite(item)}
                    >
                      {item.meta?.favorite ? '★' : '☆'}
                    </button>
                    <button type="button" className="ory-btn ory-btn--ghost"
                      onClick={() => onTryPiece?.(pieceFor(item, rowSlot, color))}>
                      Fit it
                    </button>
                    <button type="button" className="ory-btn ory-btn--ghost"
                      onClick={() => customizingId === item.item_id ? setCustomizingId(null) : startCustomise(item)}>
                      {customizingId === item.item_id ? 'Close' : 'Customise'}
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
                  {customizingId === item.item_id && (
                    <form className="ory-edit-form" onSubmit={event => { event.preventDefault(); void saveCustomise(item) }}>
                      <label className="ory-settings-row"><span>Colour</span>
                        <input value={customDraft.color} onChange={e => setCustomDraft(d => ({ ...d, color: e.target.value }))} aria-label="Custom colour" placeholder="e.g. #d8b98a or emerald" />
                      </label>
                      <label className="ory-settings-row"><span>Material</span>
                        <input value={customDraft.material} onChange={e => setCustomDraft(d => ({ ...d, material: e.target.value }))} aria-label="Custom material" placeholder="silk, denim, knit…" />
                      </label>
                      <label className="ory-settings-row"><span>Pattern</span>
                        <input value={customDraft.pattern} onChange={e => setCustomDraft(d => ({ ...d, pattern: e.target.value }))} aria-label="Custom pattern" placeholder="stripe, floral, houndstooth…" />
                      </label>
                      <label className="ory-settings-row"><span>Print</span>
                        <input value={customDraft.print} onChange={e => setCustomDraft(d => ({ ...d, print: e.target.value }))} aria-label="Custom print" placeholder="graphic, monogram…" />
                      </label>
                      <label className="ory-settings-row"><span>Tags</span>
                        <input value={customDraft.tags} onChange={e => setCustomDraft(d => ({ ...d, tags: e.target.value }))} aria-label="Wardrobe tags" placeholder="comma separated" />
                      </label>
                      <label className="ory-settings-row"><span>Occasions</span>
                        <input value={customDraft.occasions} onChange={e => setCustomDraft(d => ({ ...d, occasions: e.target.value }))} aria-label="Wardrobe occasions" placeholder="work, evening, wedding" />
                      </label>
                      <label className="ory-settings-row"><span>Seasons</span>
                        <input value={customDraft.seasons} onChange={e => setCustomDraft(d => ({ ...d, seasons: e.target.value }))} aria-label="Wardrobe seasons" placeholder="spring, summer, autumn, winter" />
                      </label>
                      <label className="ory-settings-row"><span>Notes</span>
                        <input value={customDraft.notes} onChange={e => setCustomDraft(d => ({ ...d, notes: e.target.value }))} aria-label="Customisation notes" maxLength={500} />
                      </label>
                      <p className="ory-note">Your overlay is saved beside the garment. The original item and its owner record stay unchanged.</p>
                      <button type="submit" className="ory-btn ory-btn--primary" disabled={metaBusyId === item.item_id}>
                        {metaBusyId === item.item_id ? 'Saving…' : 'Save customisation'}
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
  look, preview, onTry, onClearPreview, onWearPreview, onBought, onOpenShop, onOpenWardrobe, avatarBuild, avatarBody,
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
  /** The saved body spec, so fitting uses the whole body, not only build. */
  avatarBody?: { height_m: number; build: number; shoulder_width: number; head_scale: number; leg_length: number }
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
      avatar: avatarBody ? { body: avatarBody } : { build: avatarBuild },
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
      <TryOnStudioEmbed />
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

export function BoutiqueBrowsePanel({ reloadKey, onBought }: { reloadKey: number; onBought?: () => void }) {
  const runtime = useGameRuntime()
  const [boutiques, setBoutiques] = useState<PlayerBoutique[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busyKey, setBusyKey] = useState<string | null>(null)

  const refresh = useCallback(() => {
    setLoading(true)
    setError('')
    void runtime.gateway.fashion.loadBoutiques()
      .then(rows => setBoutiques(rows))
      .catch(err => setError(err instanceof Error ? err.message : 'The player boutiques are unavailable right now.'))
      .finally(() => setLoading(false))
  }, [runtime])

  useEffect(() => { refresh() }, [refresh, reloadKey])

  const buy = async (boutique: PlayerBoutique, itemId: string, name: string) => {
    const key = `${boutique.boutique_id}:${itemId}`
    setBusyKey(key)
    setError('')
    setMessage('')
    try {
      const result = await runtime.gateway.fashion.buyFromBoutique(
        boutique.boutique_id, itemId, 1, `${key}:${Date.now()}`,
      )
      setMessage(
        result.replayed
          ? `${name} was already yours from ${boutique.name}. Nothing was charged twice.`
          : `Bought ${name} from ${boutique.name} for ⛁${result.paid}.`,
      )
      onBought?.()
      refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That purchase could not be completed. Nothing was charged.')
    } finally {
      setBusyKey(null)
    }
  }

  return (
    <div className="ory-shop-panel">
      <div className="ory-shop-head">
        <p className="ory-lead">Player boutiques: owners set the stock, prices and opening hours. Buying delivers the piece straight to your inventory.</p>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={refresh} disabled={loading}>Refresh</button>
      </div>
      {loading && <p className="ory-note">Opening the shutters…</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {message && <p className="ory-shop-message" role="status">{message}</p>}
      {!loading && boutiques.length === 0 && !error && (
        <p className="ory-note">No player boutiques are open yet. Open one from the business section below.</p>
      )}
      <div className="ory-shop-grid">
        {boutiques.map(boutique => {
          const multiplier = boutique.price_multiplier ?? 1
          const shelf = (boutique.stock ?? []).filter(entry => entry.qty > 0)
          return (
            <article key={boutique.boutique_id} className="ory-shop-card">
              <div className="ory-shop-copy">
                <small>{boutique.destination_id || 'ORVYNE Lane'} · reputation {boutique.reputation}</small>
                <h3>{boutique.name}</h3>
                <p className="ory-note">
                  {boutique.status === 'open' ? 'Open' : 'Closed'}
                  {boutique.hours?.open !== undefined ? ` · ${boutique.hours.open}:00–${boutique.hours.close}:00` : ''}
                  {` · prices ×${multiplier.toFixed(2)}`}
                </p>
                {shelf.length === 0 && <p className="ory-note">Sold out right now.</p>}
                {shelf.map(entry => {
                  const key = `${boutique.boutique_id}:${entry.item_id}`
                  const price = Math.round(entry.price * multiplier)
                  return (
                    <div key={entry.item_id} className="ory-shop-buy">
                      <span>{entry.name} · ⛁{price} · {entry.qty} left</span>
                      <button
                        type="button"
                        className="ory-btn ory-btn--primary"
                        disabled={busyKey !== null || boutique.status !== 'open'}
                        onClick={() => void buy(boutique, entry.item_id, entry.name)}
                      >
                        {busyKey === key ? 'Buying…' : 'Buy'}
                      </button>
                    </div>
                  )
                })}
              </div>
            </article>
          )
        })}
      </div>
    </div>
  )
}

export function BusinessPanel({ reloadKey, onChanged }: { reloadKey: number; onChanged?: () => void }) {
  const runtime = useGameRuntime()
  const [data, setData] = useState<MyBoutiques | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, { userId: string; share: string }>>({})
  const [supplyCatalogue, setSupplyCatalogue] = useState<SupplyCatalogueEntry[]>([])
  const [supplyDrafts, setSupplyDrafts] = useState<Record<string, { sku: string; qty: string }>>({})
  const [supplyOrders, setSupplyOrders] = useState<Record<string, SupplyOrder[]>>({})
  const [pricingDrafts, setPricingDrafts] = useState<Record<string, { multiplier: string; open: string; close: string }>>({})
  const [staffDrafts, setStaffDrafts] = useState<Record<string, { name: string; role: string; salary: string }>>({})
  const [studio, setStudio] = useState<FashionStudioState | null>(null)
  const [orders, setOrders] = useState<ProductionOrder[]>([])
  const [prodName, setProdName] = useState('')
  const [studioBusy, setStudioBusy] = useState(false)

  const refresh = () => {
    void runtime.gateway.fashion.listMyBoutiques().then(setData)
    void runtime.gateway.fashion.loadFashionStudio().then(setStudio).catch(() => undefined)
    void runtime.gateway.fashion.listProductionOrders().then(setOrders).catch(() => undefined)
  }

  useEffect(() => {
    let active = true
    runtime.gateway.fashion.listMyBoutiques()
      .then(next => { if (active) setData(next) })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Your boutiques are unavailable right now.') })
    runtime.gateway.fashion.loadFashionStudio()
      .then(s => { if (active) setStudio(s) })
      .catch(() => undefined)
    runtime.gateway.fashion.listProductionOrders()
      .then(o => { if (active) setOrders(o) })
      .catch(() => undefined)
    runtime.gateway.fashion.loadSupplyCatalogue()
      .then(rows => { if (active) setSupplyCatalogue(rows) })
      .catch(() => { if (active) setSupplyCatalogue([]) })
    return () => { active = false }
  }, [reloadKey, runtime])

  useEffect(() => {
    if (!data) return
    let active = true
    Promise.all(data.owned.map(boutique => runtime.gateway.fashion.loadSupplyOrders(boutique.boutique_id)
      .then(rows => [boutique.boutique_id, rows] as const)
      .catch(() => [boutique.boutique_id, [] as SupplyOrder[]] as const)))
      .then(entries => { if (active) setSupplyOrders(Object.fromEntries(entries)) })
    return () => { active = false }
  }, [data, runtime])

  const draftFor = (boutiqueId: string) => drafts[boutiqueId] ?? { userId: '', share: '10' }
  const setDraft = (boutiqueId: string, patch: Partial<{ userId: string; share: string }>) => {
    setDrafts(prev => ({ ...prev, [boutiqueId]: { ...(prev[boutiqueId] ?? { userId: '', share: '10' }), ...patch } }))
  }

  const addPartner = async (boutique: PlayerBoutique) => {
    const draft = draftFor(boutique.boutique_id)
    const userId = draft.userId.trim()
    const share = parsePartnerShare(draft.share)
    if (!userId || share === null) {
      setError('Enter a partner user id and a share between 1 and 90%.')
      return
    }
    setBusyId(boutique.boutique_id)
    setError('')
    setNote('')
    try {
      await runtime.gateway.fashion.addBoutiquePartner(boutique.boutique_id, userId, share)
      setNote(`${userId} now earns ${share}% of ${boutique.name}.`)
      setDrafts(prev => ({ ...prev, [boutique.boutique_id]: { userId: '', share: '10' } }))
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That partner could not be added.')
    } finally {
      setBusyId(null)
    }
  }

  const removePartner = async (boutique: PlayerBoutique, partnerId: string) => {
    setBusyId(boutique.boutique_id)
    setError('')
    setNote('')
    try {
      await runtime.gateway.fashion.removeBoutiquePartner(boutique.boutique_id, partnerId)
      setNote(`${partnerId} no longer shares ${boutique.name}.`)
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That partner could not be removed.')
    } finally {
      setBusyId(null)
    }
  }

  const supplyDraftFor = (boutiqueId: string) => supplyDrafts[boutiqueId]
    ?? { sku: supplyCatalogue[0]?.sku ?? '', qty: '1' }
  const setSupplyDraft = (boutiqueId: string, patch: Partial<{ sku: string; qty: string }>) => {
    setSupplyDrafts(prev => ({
      ...prev,
      [boutiqueId]: { ...(prev[boutiqueId] ?? { sku: supplyCatalogue[0]?.sku ?? '', qty: '1' }), ...patch },
    }))
  }

  const orderSupply = async (boutique: PlayerBoutique) => {
    const draft = supplyDraftFor(boutique.boutique_id)
    const qty = parseSupplyQuantity(draft.qty)
    if (!draft.sku || qty === null) {
      setError('Choose a supply SKU and a quantity between 1 and 50.')
      return
    }
    setBusyId(boutique.boutique_id)
    setError('')
    setNote('')
    try {
      const result = await runtime.gateway.fashion.placeSupplyOrder(boutique.boutique_id, draft.sku, qty)
      setNote(`${boutique.name}: ${qty} × ${result.order.name} delivered for ⛁${result.paid}${result.discount_percent ? ` (${result.discount_percent}% tier discount)` : ''}.`)
      setSupplyOrders(prev => ({ ...prev, [boutique.boutique_id]: [result.order, ...(prev[boutique.boutique_id] ?? [])] }))
      setSupplyDrafts(prev => ({ ...prev, [boutique.boutique_id]: { ...draft, qty: '1' } }))
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That supply order could not be placed.')
    } finally {
      setBusyId(null)
    }
  }

  const pricingFor = (boutique: PlayerBoutique) => pricingDrafts[boutique.boutique_id]
    ?? {
      multiplier: String(boutique.price_multiplier ?? 1),
      open: String(boutique.hours?.open ?? 9),
      close: String(boutique.hours?.close ?? 20),
    }
  const setPricingDraft = (boutiqueId: string, patch: Partial<{ multiplier: string; open: string; close: string }>) => {
    setPricingDrafts(prev => ({ ...prev, [boutiqueId]: { ...(prev[boutiqueId] ?? { multiplier: '1', open: '9', close: '20' }), ...patch } }))
  }

  const savePricing = async (boutique: PlayerBoutique) => {
    const draft = pricingFor(boutique)
    const multiplier = parsePriceMultiplier(draft.multiplier)
    const open = Math.trunc(Number(draft.open))
    const close = Math.trunc(Number(draft.close))
    if (multiplier === null || !Number.isFinite(open) || !Number.isFinite(close) || open < 0 || open > 23 || close < 1 || close > 24) {
      setError('Enter a price multiplier from 0.5 to 3 and opening hours (open 0–23, close 1–24).')
      return
    }
    setBusyId(boutique.boutique_id)
    setError('')
    setNote('')
    try {
      await runtime.gateway.fashion.setBoutiquePricing(boutique.boutique_id, multiplier, { open, close })
      setNote(`${boutique.name}: prices ×${multiplier}, open ${open}:00–${close}:00.`)
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Those boutique settings could not be saved.')
    } finally {
      setBusyId(null)
    }
  }

  const staffFor = (boutiqueId: string) => staffDrafts[boutiqueId] ?? { name: '', role: 'assistant', salary: '40' }
  const setStaffDraft = (boutiqueId: string, patch: Partial<{ name: string; role: string; salary: string }>) => {
    setStaffDrafts(prev => ({ ...prev, [boutiqueId]: { ...(prev[boutiqueId] ?? { name: '', role: 'assistant', salary: '40' }), ...patch } }))
  }

  const hireStaff = async (boutique: PlayerBoutique) => {
    const draft = staffFor(boutique.boutique_id)
    const salary = Math.max(0, Math.trunc(Number(draft.salary)))
    if (!draft.name.trim() || !Number.isFinite(salary)) {
      setError('Enter a staff name and a daily salary.')
      return
    }
    setBusyId(boutique.boutique_id)
    setError('')
    setNote('')
    try {
      const result = await runtime.gateway.fashion.hireBoutiqueStaff(boutique.boutique_id, {
        name: draft.name.trim(), role: draft.role, salary,
      })
      setNote(`${result.employee.name} joined ${boutique.name} as ${result.employee.role}.`)
      setStaffDraft(boutique.boutique_id, { name: '' })
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That staff member could not be hired.')
    } finally {
      setBusyId(null)
    }
  }

  const rows = [...(data?.owned ?? []), ...(data?.partnered ?? [])]

  return (
    <section className="ory-shop-panel">
      <h3>My boutiques</h3>
      <p className="ory-lead">Every rail you own or share. Partners earn their revenue share on each sale; owners keep the remainder and control who joins.</p>
      {data && (
        <p className="ory-note">
          {data.reputation.tier_name} · {data.reputation.score} reputation · {data.reputation.perks.wholesale_discount_percent}% wholesale discount
          {data.reputation.perks.premium_supply_access ? ' · premium supply unlocked' : ''}
        </p>
      )}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-shop-message" role="status">{note}</p>}
      {!data && !error && <p className="ory-note">Opening the books…</p>}
      {data && rows.length === 0 && <p className="ory-note">You do not own or partner in a boutique yet. Open one at a boutique counter to start trading.</p>}
      <div className="ory-friend-list">
        {rows.map(boutique => {
          const partners = boutique.partners ?? []
          const share = boutique.role === 'owner' ? ownerSharePercent(partners) : boutique.share_percent
          const draft = draftFor(boutique.boutique_id)
          return (
            <article key={boutique.boutique_id} className="ory-friend">
              <div className="ory-friend-copy">
                <strong>{boutique.name}</strong>
                <small>
                  {partnerRoleLabel(boutique.role)} · {share}% revenue share · {boutique.stock_units} units in stock · ⛁ {boutique.revenue}
                </small>
                <p>{boutique.status === 'open' ? 'Open for trading' : 'Closed'} · boutique reputation {boutique.reputation} · {partners.length} partner{partners.length === 1 ? '' : 's'} · rent ⛁ {boutique.rent_due ?? 0}/day · wages ⛁ {boutique.payroll_daily ?? 0}/day</p>
                {partners.length > 0 && (
                  <div className="ory-chip-row">
                    {partners.map(partner => (
                      <span key={partner.user_id} className="ory-chip">
                        {partner.user_id} · {partner.share_percent}%
                        {boutique.role === 'owner' && (
                          <button
                            type="button" className="ory-btn ory-btn--ghost"
                            disabled={busyId === boutique.boutique_id}
                            onClick={() => void removePartner(boutique, partner.user_id)}
                          >
                            Remove
                          </button>
                        )}
                      </span>
                    ))}
                  </div>
                )}
                {boutique.role === 'owner' && (
                  <div className="ory-row">
                    <input
                      value={draft.userId}
                      onChange={event => setDraft(boutique.boutique_id, { userId: event.target.value })}
                      placeholder="Partner user id" maxLength={64}
                      aria-label={`Partner user id for ${boutique.name}`}
                    />
                    <input
                      value={draft.share}
                      onChange={event => setDraft(boutique.boutique_id, { share: event.target.value })}
                      type="number" min={1} max={90}
                      aria-label={`Partner share percent for ${boutique.name}`}
                    />
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busyId === boutique.boutique_id}
                      onClick={() => void addPartner(boutique)}
                    >
                      {busyId === boutique.boutique_id ? 'Saving…' : 'Add partner'}
                    </button>
                  </div>
                )}
                {boutique.role === 'owner' && (
                  <div>
                    <h5>Wholesale</h5>
                    <div className="ory-row">
                      <select
                        value={supplyDraftFor(boutique.boutique_id).sku}
                        onChange={event => setSupplyDraft(boutique.boutique_id, { sku: event.target.value })}
                        aria-label={`Supply SKU for ${boutique.name}`}
                      >
                        {supplyCatalogue.map(entry => (
                          <option key={entry.sku} value={entry.sku}>
                            {entry.name} · ⛁{entry.unit_cost}{entry.min_tier ? ` · ${entry.min_tier}+` : ''}
                          </option>
                        ))}
                      </select>
                      <input
                        value={supplyDraftFor(boutique.boutique_id).qty}
                        onChange={event => setSupplyDraft(boutique.boutique_id, { qty: event.target.value })}
                        type="number" min={1} max={50}
                        aria-label={`Supply quantity for ${boutique.name}`}
                      />
                      <button
                        type="button" className="ory-btn ory-btn--ghost"
                        disabled={busyId === boutique.boutique_id || supplyCatalogue.length === 0}
                        onClick={() => void orderSupply(boutique)}
                      >
                        {busyId === boutique.boutique_id ? 'Ordering…' : 'Order stock'}
                      </button>
                    </div>
                    {(supplyOrders[boutique.boutique_id] ?? []).slice(0, 3).map(order => (
                      <p key={order.order_id} className="ory-note">
                        {order.name} ×{order.qty} · ⛁{order.total_cost} · {order.status}
                      </p>
                    ))}
                  </div>
                )}
                <div>
                  <h5>Pricing &amp; hours</h5>
                  <div className="ory-row">
                    <input
                      type="number" min={0.5} max={3} step={0.01}
                      value={pricingFor(boutique).multiplier}
                      onChange={event => setPricingDraft(boutique.boutique_id, { multiplier: event.target.value })}
                      aria-label={`Price multiplier for ${boutique.name}`}
                    />
                    <input
                      type="number" min={0} max={23}
                      value={pricingFor(boutique).open}
                      onChange={event => setPricingDraft(boutique.boutique_id, { open: event.target.value })}
                      aria-label={`Opening hour for ${boutique.name}`}
                    />
                    <input
                      type="number" min={1} max={24}
                      value={pricingFor(boutique).close}
                      onChange={event => setPricingDraft(boutique.boutique_id, { close: event.target.value })}
                      aria-label={`Closing hour for ${boutique.name}`}
                    />
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busyId === boutique.boutique_id}
                      onClick={() => void savePricing(boutique)}
                    >
                      Save pricing
                    </button>
                  </div>
                </div>
                <div>
                  <h5>Staff</h5>
                  {(boutique.employees ?? []).map(employee => (
                    <p key={employee.employee_id} className="ory-note">
                      {employee.name} · {employee.role} · ⛁{employee.salary}/day
                    </p>
                  ))}
                  <div className="ory-row">
                    <input
                      value={staffFor(boutique.boutique_id).name}
                      onChange={event => setStaffDraft(boutique.boutique_id, { name: event.target.value })}
                      placeholder="Staff name" maxLength={80}
                      aria-label={`Staff name for ${boutique.name}`}
                    />
                    <select
                      value={staffFor(boutique.boutique_id).role}
                      onChange={event => setStaffDraft(boutique.boutique_id, { role: event.target.value })}
                      aria-label={`Staff role for ${boutique.name}`}
                    >
                      {['assistant', 'stylist', 'manager', 'tailor', 'security'].map(role => (
                        <option key={role} value={role}>{role}</option>
                      ))}
                    </select>
                    <input
                      type="number" min={0} max={100000}
                      value={staffFor(boutique.boutique_id).salary}
                      onChange={event => setStaffDraft(boutique.boutique_id, { salary: event.target.value })}
                      aria-label={`Staff salary for ${boutique.name}`}
                    />
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busyId === boutique.boutique_id}
                      onClick={() => void hireStaff(boutique)}
                    >
                      Hire
                    </button>
                  </div>
                </div>
              </div>
            </article>
          )
        })}
      </div>

      {studio && (
        <div className="ory-studio-box">
          <h4>Design studio &amp; manufacturing</h4>
          <p className="ory-note">
            Level {studio.level} · Capacity {studio.capacity} · Materials:{' '}
            {Object.entries(studio.materials ?? {}).map(([k, v]) => `${k} ${v}`).join(', ') || 'none'}
          </p>
          <div className="ory-row">
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={studioBusy}
              onClick={() => {
                setStudioBusy(true)
                void runtime.gateway.fashion.buyStudioMaterial('silk', 5)
                  .then(() => { setNote('Bought 5 silk bolts.'); refresh(); onChanged?.() })
                  .catch(err => setError(err instanceof Error ? err.message : 'Could not buy silk.'))
                  .finally(() => setStudioBusy(false))
              }}
            >
              Buy 5 silk
            </button>
            <input
              type="text" value={prodName} onChange={e => setProdName(e.target.value)}
              placeholder="New garment run…" aria-label="Production garment name"
            />
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={studioBusy || prodName.trim().length < 2}
              onClick={() => {
                setStudioBusy(true)
                void runtime.gateway.fashion.startProduction({ item_name: prodName.trim(), category: 'top', quantity: 2 })
                  .then(ord => { setProdName(''); setNote(`Started production: ${ord.item_name}.`); refresh() })
                  .catch(err => setError(err instanceof Error ? err.message : 'Could not start production.'))
                  .finally(() => setStudioBusy(false))
              }}
            >
              Manufacture 2
            </button>
          </div>
          {orders.map(ord => (
            <div key={ord.order_id} className="ory-row">
              <span><strong>{ord.item_name}</strong> ×{ord.quantity} · {ord.progress}% · {ord.status}</span>
              {ord.status === 'running' && (
                <button
                  type="button" className="ory-btn ory-btn--ghost" disabled={studioBusy}
                  onClick={() => {
                    setStudioBusy(true)
                    void runtime.gateway.fashion.advanceProduction(ord.order_id, 1)
                      .then(() => { setNote(`Advanced ${ord.item_name}.`); refresh() })
                      .catch(err => setError(err instanceof Error ? err.message : 'Could not advance order.'))
                      .finally(() => setStudioBusy(false))
                  }}
                >
                  Advance 1d
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

export function NpcBusinessPanel({ onChanged }: { onChanged?: () => void }) {
  const runtime = useGameRuntime()
  const [rows, setRows] = useState<NpcBusinessRow[]>([])
  const [amounts, setAmounts] = useState<Record<string, string>>({})
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')

  const load = useCallback(() => runtime.gateway.npcLife.listBusinesses()
    .then(setRows)
    .catch(err => setError(err instanceof Error ? err.message : 'Neighbour businesses are unavailable right now.')), [runtime])

  useEffect(() => {
    void load()
  }, [load])

  const support = async (row: NpcBusinessRow) => {
    const amount = parsePatronageAmount(amounts[row.npc_id] ?? '25')
    if (amount === null) {
      setError('Enter 1–500 ORV to support a business.')
      return
    }
    setBusyId(row.npc_id)
    setError('')
    setNote('')
    try {
      const outcome = await runtime.gateway.npcLife.patronizeBusiness(row.npc_id, amount)
      setNote(outcome.replayed
        ? `That ${amount} ORV support was already recorded for ${row.business_name}.`
        : `Supported ${row.business_name} with ${amount} ORV. ${row.npc_name} will remember it.`)
      await load()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That support could not be completed.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className="ory-shop-panel">
      <h3>Neighbours' businesses</h3>
      <p className="ory-lead">Support an NPC-run shop with ORV. The credits stay in that shop's wallet, and the owner remembers who helped.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-shop-message" role="status">{note}</p>}
      {!rows.length && !error && <p className="ory-note">No NPC businesses are open right now.</p>}
      <div className="ory-friend-list">
        {rows.map(row => (
          <article key={row.npc_id} className="ory-friend">
            <div className="ory-friend-copy">
              <strong>{row.business_name}</strong>
              <small>{npcBusinessSubtitle(row)}</small>
              <p>⛁ {row.orv_wallet_credits} in the shop wallet · {row.patron_count} patron{row.patron_count === 1 ? '' : 's'} · {row.patronage_total} ORV supported</p>
              <div className="ory-row">
                <input
                  type="number" min={1} max={500}
                  value={amounts[row.npc_id] ?? '25'}
                  onChange={event => setAmounts(current => ({ ...current, [row.npc_id]: event.target.value }))}
                  aria-label={`Support amount for ${row.business_name}`}
                />
                <button
                  type="button" className="ory-btn ory-btn--ghost"
                  disabled={busyId === row.npc_id}
                  onClick={() => void support(row)}
                >
                  {busyId === row.npc_id ? 'Supporting…' : 'Support shop'}
                </button>
              </div>
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}

export function BodyMeasurementsPanel() {
  const runtime = useGameRuntime()
  const avatar = useGameState().avatar
  const [profile, setProfile] = useState<BodyProfile | null>(null)
  const [presets, setPresets] = useState<BodyPreset[]>([])
  const [draft, setDraft] = useState({ bust: '', waist: '', hip: '' })
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const applyProfile = (next: BodyProfile) => {
    setProfile(next)
    setDraft(measurementDraft(next.measurements_cm))
  }

  useEffect(() => {
    let active = true
    Promise.all([runtime.gateway.fashion.loadBodyProfile(), runtime.gateway.fashion.loadBodyPresets()])
      .then(([nextProfile, nextPresets]) => {
        if (!active) return
        applyProfile(nextProfile)
        setPresets(nextPresets)
      })
      .catch(err => { if (active) setError(err instanceof Error ? err.message : 'Your body profile is unavailable right now.') })
    return () => { active = false }
  }, [runtime])

  const applyToAvatar = async () => {
    if (!profile) return
    const patch = bodySpecPatchFromMeasurements(profile.measurements_cm)
    if (!Object.keys(patch).length) {
      setError('Save at least one measurement before applying it to the avatar.')
      return
    }
    setBusy(true)
    setError('')
    setNote('')
    try {
      const base = avatar.props.modelSpec ?? withManualAvatarSpec(null, {})
      const next = withManualAvatarSpec(base, patch)
      await runtime.gateway.identity.saveAvatarModel(next)
      runtime.dispatch({ type: 'avatar.changed', avatar: { ...avatar.props, modelSpec: next } })
      setNote('Your 3D avatar now matches the saved measurements.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Those measurements could not be applied to the avatar.')
    } finally {
      setBusy(false)
    }
  }

  const saveMeasurements = async () => {
    const patch = measurementPatch(draft)
    if (!patch) {
      setError('Enter at least one measurement between 40 and 220 cm.')
      return
    }
    setBusy(true)
    setError('')
    setNote('')
    try {
      const next = await runtime.gateway.fashion.updateBodyProfile({ measurements_cm: patch })
      applyProfile(next)
      setNote('Measurements saved. Fitting reports now use them.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Those measurements could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const applyPreset = async (name: string) => {
    setBusy(true)
    setError('')
    setNote('')
    try {
      const next = await runtime.gateway.fashion.updateBodyProfile({ preset: name })
      applyProfile(next)
      setNote(`Applied the ${name} body preset.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That body preset could not be applied.')
    } finally {
      setBusy(false)
    }
  }

  const measurements = Object.entries(profile?.measurements_cm ?? {})

  return (
    <section className="ory-shop-panel">
      <h3>Body measurements</h3>
      <p className="ory-lead">The same body is used by the wardrobe, fitting room, jewellery preview and home mirror. Adjust bust, waist or hip when a tape measure disagrees with the sliders.</p>
      {profile && (
        <p className="ory-note">
          {profile.shape.replaceAll('_', ' ')} shape · {profile.avatar_type} · preset {profile.preset || 'custom'} · v{profile.version}
        </p>
      )}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-shop-message" role="status">{note}</p>}
      {!profile && !error && <p className="ory-note">Taking your measurements…</p>}
      {measurements.length > 0 && (
        <div className="ory-chip-row">
          {measurements.map(([zone, value]) => (
            <span key={zone} className="ory-chip">{zone.replaceAll('_', ' ')} · {value} cm</span>
          ))}
        </div>
      )}
      {presets.length > 0 && (
        <div className="ory-chip-row" aria-label="Body presets">
          {presets.map(preset => (
            <button
              key={preset.name} type="button"
              className={profile?.preset === preset.name ? 'active' : ''}
              disabled={busy}
              onClick={() => void applyPreset(preset.name)}
            >
              {preset.name}
            </button>
          ))}
        </div>
      )}
      <div className="ory-row">
        {(['bust', 'waist', 'hip'] as const).map(zone => (
          <label key={zone}>
            <span>{zone} (cm)</span>
            <input
              type="number" min={40} max={220} step={0.1}
              value={draft[zone]}
              onChange={event => setDraft(current => ({ ...current, [zone]: event.target.value }))}
              aria-label={`${zone} measurement in centimetres`}
            />
          </label>
        ))}
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void saveMeasurements()}>
          {busy ? 'Saving…' : 'Save measurements'}
        </button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !profile} onClick={() => void applyToAvatar()}>
          Apply to 3D avatar
        </button>
      </div>
    </section>
  )
}

export function FriendsPanel({ hour, onSay }: { hour: number; onSay: (line: string) => void }) {
  const runtime = useGameRuntime()
  const [bonds, setBonds] = useState<Record<string, NpcSocialBond>>({})
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)

  const loadBonds = useCallback(() => runtime.gateway.npcLife.socialBonds(LANE_NPCS.map(npc => npc.id))
    .then(rows => { setBonds(Object.fromEntries(rows.map(row => [row.npc_id, row]))) })
    .catch(err => { setError(err instanceof Error ? err.message : 'Neighbour bonds are unavailable right now.') }), [runtime])

  useEffect(() => { void loadBonds() }, [loadBonds])

  const hangOut = async (npcId: string, name: string, line: string) => {
    setBusyId(npcId)
    setError('')
    try {
      await runtime.gateway.npcLife.interact(npcId, { kind: 'chat', note: 'Hanging out on the Lane' })
      await loadBonds()
      const message = `${name}: “${line}”`
      setNotice(message)
      onSay(message)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That neighbour could not talk right now.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="ory-friends-panel">
      <p className="ory-lead">The Lane is full of people with their own day. Say hello, hear what they are doing, and build a persistent neighbourhood bond.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {notice && <p className="ory-shop-message" role="status">{notice}</p>}
      <div className="ory-friend-list">
        {LANE_NPCS.map(npc => {
          const place = placeAt(npc, hour)
          const line = lineAt(npc, hour)
          const bond = bonds[npc.id]
          const deep = bond?.deep_state
          const kind = bond?.kind ?? 'stranger'
          const color = `#${npc.primary.toString(16).padStart(6, '0')}`
          return (
            <article key={npc.id} className="ory-friend">
              <span className="ory-friend-dot" style={{ background: color }} aria-hidden>{npc.name.slice(0, 1)}</span>
              <div className="ory-friend-copy">
                <strong>{npc.name}</strong>
                <small>{npc.role} · {place.label}</small>
                <p>“{line}”</p>
                {deep && (
                  <p className="ory-note" aria-label={`${npc.name} is ${deep.activity ?? 'idle'}${deep.place ? ` at ${deep.place}` : ''}`}>
                    Now: {deep.activity ?? 'idle'}{deep.place ? ` at ${deep.place}` : ''}
                    {deep.emotion ? ` · feeling ${deep.emotion}` : ''}
                    {typeof deep.friendship_points === 'number' ? ` · ${deep.friendship_points} friendship pts` : ''}
                    {deep.top_memory ? ` · remembers: ${deep.top_memory}` : ''}
                  </p>
                )}
                <div className="ory-bonds" aria-label={`${npc.name} bond ${kind}`}>
                  <span>{bondHearts(kind)}</span>
                  <small>
                    {bondLabel(kind)}
                    {bond?.milestones?.length ? ` · ${latestMilestoneLabel(bond.milestones)}` : ''}
                  </small>
                  <button
                    type="button" className="ory-btn ory-btn--ghost"
                    disabled={busyId === npc.id}
                    onClick={() => void hangOut(npc.id, npc.name, line)}
                  >
                    {busyId === npc.id ? 'Talking…' : 'Hang out'}
                  </button>
                </div>
              </div>
            </article>
          )
        })}
      </div>
      <p className="ory-note">Bonds and milestones are part of your persistent ORVYNE world and follow you across devices.</p>
    </div>
  )
}
