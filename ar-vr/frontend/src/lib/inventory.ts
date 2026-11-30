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

export function placeableFurnitureType(item: InventorySlot): FurnitureType | null {
  if (!item?.placeable) return null
  return item.id as FurnitureType
}
