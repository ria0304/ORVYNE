import { FURNITURE_ICONS, FURNITURE_SPECS, type FurnitureType } from './furniture'
import { RESOURCE_DEFINITIONS } from './crafting'

export const HOTBAR_SIZE = 9
export const STORAGE_SIZE = 24

export const INVENTORY_CATEGORIES = [
  'furniture', 'decoration', 'lighting', 'plants', 'storage', 'electronics',
  'clothing', 'accessories', 'jewellery', 'materials', 'collectibles',
] as const

export type InventoryCategory = typeof INVENTORY_CATEGORIES[number]

export interface InventoryItem {
  id: string
  label: string
  icon: string
  category: InventoryCategory
  quantity: number
  placeable: boolean
  source: 'batisse' | 'wya' | 'tryon' | 'velaris' | 'gathered' | 'crafted' | null
  metadata: Record<string, string>
}

export type InventorySlot = InventoryItem | null

interface CatalogEntry {
  label: string
  icon: string
  category: InventoryCategory
  placeable: boolean
  source: InventoryItem['source']
}

const FURNITURE_CATEGORY: Partial<Record<FurnitureType, InventoryCategory>> = {
  sofa: 'furniture', 'coffee table': 'furniture', bed: 'furniture', nightstand: 'furniture',
  counter: 'furniture', vanity: 'furniture', wardrobe: 'furniture', 'fitting-room': 'furniture',
  table: 'furniture', 'display case': 'furniture', lamp: 'lighting', plant: 'plants',
  rug: 'decoration', painting: 'decoration',
  'outfit mannequin': 'decoration', 'atelier pedestal': 'decoration',
  'atrium planter': 'plants', 'framed memory': 'decoration', 'luna dock': 'furniture',
}

const EXTRA_CATALOG: Record<string, CatalogEntry> = {
  'wya-garment': { label: 'WYA garment', icon: '👗', category: 'clothing', placeable: false, source: 'wya' },
  'tryon-preview': { label: 'TryOn preview', icon: '🧥', category: 'clothing', placeable: false, source: 'tryon' },
  'velaris-design': { label: 'VELARIS design', icon: '💍', category: 'jewellery', placeable: false, source: 'velaris' },
  'storage-box': { label: 'Storage box', icon: '📦', category: 'storage', placeable: false, source: 'batisse' },
  'material-wood': { label: 'Wood', icon: '🪵', category: 'materials', placeable: false, source: 'batisse' },
  'material-stone': { label: 'Stone', icon: '🪨', category: 'materials', placeable: false, source: 'batisse' },
  'collectible-token': { label: 'Collectible', icon: '🏅', category: 'collectibles', placeable: false, source: null },
  'mall-lamp': { label: 'Mall lamp', icon: '💡', category: 'lighting', placeable: true, source: 'batisse' },
  'mall-plant': { label: 'Mall plant', icon: '🪴', category: 'plants', placeable: true, source: 'batisse' },
  'mall-vase': { label: 'Mall vase', icon: '🏺', category: 'decoration', placeable: true, source: 'batisse' },
  'mall-decor': { label: 'Mall decor', icon: '🖼️', category: 'decoration', placeable: true, source: 'batisse' },
  'mall-rug': { label: 'Mall rug', icon: '🟥', category: 'decoration', placeable: true, source: 'batisse' },
}

const RESOURCE_CATALOG: Record<string, CatalogEntry> = Object.fromEntries(
  Object.values(RESOURCE_DEFINITIONS).map(resource => [
    `resource-${resource.id}`,
    { label: resource.name, icon: resource.icon, category: 'materials' as InventoryCategory, placeable: false, source: 'gathered' as const },
  ]),
)

const catalog: Record<string, CatalogEntry> = {
  ...EXTRA_CATALOG,
  ...RESOURCE_CATALOG,
}

for (const type of Object.keys(FURNITURE_SPECS) as FurnitureType[]) {
  const category = FURNITURE_CATEGORY[type] ?? 'furniture'
  catalog[type] = {
    label: type,
    icon: FURNITURE_ICONS[type],
    category,
    placeable: true,
    source: 'batisse',
  }
}

export const catalogItems = () => Object.entries(catalog)
  .map(([id, entry]) => ({ id, ...entry }))
  .sort((a, b) => a.label.localeCompare(b.label))

export function createInventoryItem(
  id: string,
  quantity = 1,
  metadata: Record<string, unknown> = {},
  source?: InventoryItem['source'],
): InventoryItem {
  const entry = catalog[id] ?? {
    label: id,
    icon: '▢',
    category: 'materials' as InventoryCategory,
    placeable: false,
    source: null,
  }
  const cleaned: Record<string, string> = {}
  for (const [key, value] of Object.entries(metadata).slice(0, 12)) {
    cleaned[key.slice(0, 50)] = String(value).slice(0, 500)
  }
  return {
    id,
    label: entry.label,
    icon: entry.icon,
    category: entry.category,
    quantity: Math.max(1, Math.min(999, Math.floor(quantity) || 1)),
    placeable: entry.placeable,
    source: source ?? entry.source,
    metadata: cleaned,
  }
}

export const emptySlots = (size: number): InventorySlot[] => Array.from({ length: size }, () => null)

/**
 * Monotonic revision of the hotbar content.
 *
 * The initial inventory GET races with the user: if they edit the hotbar while
 * it is in flight, applying the server snapshot afterwards silently undoes the
 * edit (a placed wardrobe turns back into a lamp). The response is only applied
 * when the revision is unchanged from the one captured when the request was
 * issued. The revision is advanced during render, so it is already current even
 * if the response resolves before React runs effects.
 */
export function nextInventoryRevision(
  previous: { revision: number; content: string },
  content: string,
): { revision: number; content: string } {
  return content === previous.content ? previous : { revision: previous.revision + 1, content }
}

/** Whether a server snapshot captured at `requestRevision` is still safe to apply. */
export function shouldApplyServerInventory(options: {
  requestRevision: number
  currentRevision: number
}): boolean {
  return options.requestRevision === options.currentRevision
}

export function starterInventory(): InventorySlot[] {
  const slots = emptySlots(HOTBAR_SIZE)
  const starter: string[] = ['lamp', 'table', 'plant', 'painting', 'sofa', 'rug']
  starter.forEach((id, index) => { slots[index] = createInventoryItem(id) })
  return slots
}

export function normalizeInventorySlots(raw: unknown, size: number): InventorySlot[] {
  const slots = emptySlots(size)
  if (!Array.isArray(raw)) return slots
  raw.slice(0, size).forEach((entry, index) => {
    if (!entry || typeof entry !== 'object') return
    const value = entry as Record<string, unknown>
    const id = String(value.id ?? '').trim()
    if (!id) return
    const quantity = Number(value.quantity)
    const rawSource = value.source
    const source = ['batisse', 'wya', 'tryon', 'velaris', 'gathered', 'crafted'].includes(String(rawSource))
      ? String(rawSource) as InventoryItem['source']
      : undefined
    slots[index] = createInventoryItem(
      id,
      Number.isFinite(quantity) ? quantity : 1,
      typeof value.metadata === 'object' && value.metadata ? value.metadata as Record<string, unknown> : {},
      source,
    )
  })
  return slots
}

export function assignToSlot(slots: readonly InventorySlot[], slot: number, item: InventoryItem): InventorySlot[] {
  if (slot < 0 || slot >= slots.length) return [...slots]
  const next = [...slots]
  const existing = next[slot]
  if (existing?.id === item.id) {
    next[slot] = { ...existing, quantity: Math.min(999, existing.quantity + item.quantity) }
    return next
  }
  next[slot] = item
  return next
}

export function clearInventorySlot(slots: readonly InventorySlot[], slot: number): InventorySlot[] {
  const next = [...slots]
  if (slot >= 0 && slot < next.length) next[slot] = null
  return next
}

export function consumeSlot(slots: readonly InventorySlot[], slot: number): InventorySlot[] {
  const next = [...slots]
  const item = next[slot]
  if (!item) return next
  next[slot] = item.quantity > 1 ? { ...item, quantity: item.quantity - 1 } : null
  return next
}

export function returnItemToSlots(slots: readonly InventorySlot[], item: InventoryItem): { success: boolean; slots: InventorySlot[]; slot: number } {
  const next = [...slots]
  const existing = next.findIndex(entry => entry?.id === item.id)
  if (existing >= 0) {
    next[existing] = { ...next[existing]!, quantity: Math.min(999, next[existing]!.quantity + item.quantity) }
    return { success: true, slots: next, slot: existing }
  }
  const empty = next.indexOf(null)
  if (empty >= 0) {
    next[empty] = item
    return { success: true, slots: next, slot: empty }
  }
  return { success: false, slots: next, slot: -1 }
}

export function swapSlots(slots: readonly InventorySlot[], from: number, to: number): InventorySlot[] {
  if (from === to || from < 0 || to < 0 || from >= slots.length || to >= slots.length) return [...slots]
  const next = [...slots]
  const held = next[to]
  next[to] = next[from]
  next[from] = held
  return next
}

export function transferSlot(
  fromSlots: readonly InventorySlot[],
  from: number,
  toSlots: readonly InventorySlot[],
  to: number,
): { from: InventorySlot[]; to: InventorySlot[] } {
  if (from < 0 || to < 0 || from >= fromSlots.length || to >= toSlots.length) {
    return { from: [...fromSlots], to: [...toSlots] }
  }
  const nextFrom = [...fromSlots]
  const nextTo = [...toSlots]
  const held = nextTo[to]
  nextTo[to] = nextFrom[from]
  nextFrom[from] = held
  return { from: nextFrom, to: nextTo }
}

export function matchesInventoryFilter(item: InventoryItem | null, category: InventoryCategory | 'all', query: string): boolean {
  if (!item) return false
  if (category !== 'all' && item.category !== category) return false
  const needle = query.trim().toLowerCase()
  return !needle || item.label.toLowerCase().includes(needle) || item.id.toLowerCase().includes(needle)
}

export const itemLabel = (item: InventorySlot) => item?.id ?? 'empty'

const MALL_PLACEABLE_TO_FURNITURE: Record<string, FurnitureType> = {
  'mall-lamp': 'lamp',
  'mall-plant': 'plant',
  'mall-vase': 'display case',
  'mall-decor': 'painting',
  'mall-rug': 'rug',
}

export function mallProductToInventory(product: { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string }): InventoryItem | null {
  const dest = product.destination || ''
  const sub = (product.subcategory || '').toLowerCase()
  const cat = (product.category || '').toLowerCase()
  let id = ''
  if (dest === 'batisse' || cat === 'home_decor') {
    if (sub === 'lighting') id = 'mall-lamp'
    else if (sub === 'decor' && /plant|fern|bouquet|planter/i.test(product.name)) id = 'mall-plant'
    else if (sub === 'decor' && /rug|throw|cushion/i.test(product.name)) id = 'mall-rug'
    else if (sub === 'decor' && /vase/i.test(product.name)) id = 'mall-vase'
    else id = 'mall-decor'
  }
  if (!id) return null
  return createInventoryItem(id, 1, {
    mallProductId: product.id,
    name: product.name,
    storeId: product.storeId ?? '',
    image: product.image ?? '',
    price: String(product.price ?? ''),
    destination: dest,
  }, 'batisse')
}

export function placeableFurnitureType(item: InventorySlot): FurnitureType | null {
  if (!item?.placeable) return null
  if (item.id in MALL_PLACEABLE_TO_FURNITURE) return MALL_PLACEABLE_TO_FURNITURE[item.id]
  if (item.id in FURNITURE_SPECS) return item.id as FurnitureType
  return null
}

/** One owned item resolved from the unified ownership record. */
export interface OwnedPlaceable {
  productId: string
  /** The player-facing product name ("Fern in pot"). */
  name: string
  /** Sandbox inventory id the placement slot uses ("mall-plant"). */
  inventoryId: string
  quantity: number
  source: InventoryItem['source']
}

/** Raw owned item row from the gateway inventory (may include extra properties like ``source``). */
type OwnedItemRow = { item_id: string; quantity?: number } & { source?: InventoryItem['source'] }

/** Resolve a single owned item row into an OwnedPlaceable, or undefined if it can't be placed. */
function resolveOwnedPlaceable(
  row: OwnedItemRow,
  byId: Map<string, { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string } | undefined>,
  mallProductToInventory: (product: { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string }) => InventoryItem | null,
): OwnedPlaceable | undefined {
  const itemId = String(row.item_id ?? '')
  let product: { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string } | undefined = undefined
  let inventoryId: string | null = null

  // Check for mall: prefix first (most common)
  if (itemId.startsWith('mall:')) {
    const cleaned = itemId.slice(5)
    product = byId.get(cleaned) ?? undefined
    if (product) {
      const mapped = mallProductToInventory(product)
      if (mapped && mapped.placeable) {
        inventoryId = mapped.id ?? `mall:${cleaned}`
      }
    }
  } else {
    // Try other source patterns: velaris:, tryon:, wya:, etc.
    for (const prefix of ['velaris:', 'tryon:', 'wya:']) {
      if (itemId.startsWith(prefix)) {
        const cleaned = itemId.slice(prefix.length)
        product = byId.get(cleaned) ?? undefined
        if (product) {
          const mapped = mallProductToInventory(product)
          if (mapped && mapped.placeable) {
            inventoryId = mapped.id ?? `${prefix.slice(0, -1)}${cleaned}`
            break
          }
        }
      }
    }
  }

  if (!product) return undefined

  const item = mallProductToInventory(product)
  if (!item || !item.placeable) return undefined

  const quantity = Math.max(0, Math.floor(Number(row.quantity || 0)))
  if (quantity <= 0) return undefined

  const source: InventoryItem['source'] = row.source as InventoryItem['source'] ?? 'batisse'
  return {
    productId: product.id,
    name: product.name,
    inventoryId: inventoryId ?? product.id,
    quantity,
    source,
  }
}

/**
 * Owned furniture-like pieces, derived from the unified ownership record
 * (``ownedItems`` rows) joined with the mall catalogue. This is what makes
 * a mall purchase actually appear in the player's inventory/BATISSE flow: the
 * ownership record is the source of truth, not a separate copy. Rows without
 * a matching catalogue product or that are not placeable (clothing, jewellery)
 * are skipped. Items from all sources (batisse, wya, tryon, velaris, gathered,
 * crafted) are considered; only placeable items with a matching catalogue
 * entry are returned.
 *
 * The ``ownedItems`` rows are expected to have at minimum ``item_id`` and
 * ``quantity``, and may carry an optional ``source`` field (e.g. ``'wya'``,
 * ``'velaris'``, ``'tryon'``) to indicate provenance.
 */
export function ownedPlaceableItems(
  ownedItems: readonly OwnedItemRow[],
  products: readonly { id: string; name: string; category?: string; subcategory?: string; destination?: string; image?: string; price?: number; storeId?: string }[],
): OwnedPlaceable[] {
  const byId = new Map(products.map(product => [product.id, product]))
  const out: OwnedPlaceable[] = []

  for (const row of ownedItems) {
    const placeable = resolveOwnedPlaceable(row, byId, mallProductToInventory)
    if (!placeable) continue

    // Accumulate quantity for duplicate product entries
    const idx = out.findIndex(p => p.productId === placeable.productId)
    if (idx >= 0) {
      out[idx].quantity += placeable.quantity
    } else {
      out.push(placeable)
    }
  }
  return out.sort((a, b) => a.name.localeCompare(b.name))
}