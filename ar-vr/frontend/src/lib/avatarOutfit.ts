import { api } from './api'
import type { AvatarOutfitPiece } from './avatar'
import { garmentKind } from './garment'
import { jewelleryOwned } from './jewelleryFit'
import type { WardrobeItem } from './wardrobe3d'

export const AVATAR_OUTFIT_SLOTS = [
  'top', 'outer', 'dress', 'bottom', 'shoes', 'bag',
  'necklace', 'ring', 'earrings', 'bracelet', 'watch',
] as const

export type AvatarOutfitSlot = typeof AVATAR_OUTFIT_SLOTS[number]
export type AvatarOutfitSource = 'wya' | 'tryon' | 'velaris' | 'crafted' | 'custom'

export interface AvatarOutfitItem {
  slot: AvatarOutfitSlot
  source: AvatarOutfitSource
  item_id: string
  name: string
  category: string
  color?: string
  preview_url?: string
  asset_url?: string
  metadata: Record<string, unknown>
  /** Canonical resolver flags (absent on legacy outfit responses). */
  ownership?: 'gateway' | 'external'
  owned?: boolean | null
  attachment?: string
}

export interface VelarisDesignSummary {
  id?: string
  name?: string
  description?: string
  jewelry_type?: string
  gemstone?: string
  metal?: string
  carat?: number
  shape?: string
}

const JEWELLERY_SLOTS: readonly AvatarOutfitSlot[] = ['necklace', 'ring', 'earrings', 'bracelet', 'watch']

const isSlot = (value: unknown): value is AvatarOutfitSlot =>
  typeof value === 'string' && (AVATAR_OUTFIT_SLOTS as readonly string[]).includes(value)

const isSource = (value: unknown): value is AvatarOutfitSource =>
  value === 'wya' || value === 'tryon' || value === 'velaris' || value === 'crafted' || value === 'custom'

const text = (value: unknown, fallback = ''): string => typeof value === 'string' ? value : fallback

const optionalText = (value: unknown): string | undefined => typeof value === 'string' && value ? value : undefined

function normalizeItem(value: unknown): AvatarOutfitItem | null {
  if (!value || typeof value !== 'object') return null
  const row = value as Record<string, unknown>
  if (!isSlot(row.slot) || typeof row.item_id !== 'string' || !row.item_id) return null
  return {
    slot: row.slot,
    source: isSource(row.source) ? row.source : 'custom',
    item_id: row.item_id,
    name: text(row.name),
    category: text(row.category),
    color: optionalText(row.color),
    preview_url: optionalText(row.preview_url),
    asset_url: optionalText(row.asset_url),
    metadata: row.metadata && typeof row.metadata === 'object' && !Array.isArray(row.metadata)
      ? row.metadata as Record<string, unknown> : {},
    ownership: row.ownership === 'gateway' || row.ownership === 'external' ? row.ownership : undefined,
    owned: typeof row.owned === 'boolean' ? row.owned : row.owned === null ? null : undefined,
    attachment: optionalText(row.attachment),
  }
}

export function normalizeAvatarOutfit(value: unknown): AvatarOutfitItem[] {
  if (!value || typeof value !== 'object') return []
  const rows = (value as Record<string, unknown>).items
  if (!Array.isArray(rows)) return []
  const seen = new Set<string>()
  return rows.map(normalizeItem).filter((item): item is AvatarOutfitItem => {
    if (!item || seen.has(item.slot)) return false
    seen.add(item.slot)
    return true
  })
}

export async function loadAvatarOutfit(): Promise<AvatarOutfitItem[]> {
  const result = await api<{ items?: unknown[] }>('/api/identity/outfit')
  return normalizeAvatarOutfit(result)
}

export async function saveAvatarOutfit(items: AvatarOutfitItem[]): Promise<AvatarOutfitItem[]> {
  // Ownership gate: jewellery can only be worn when it is owned (bought or
  // designed). Clothing pieces are not gated here.
  for (const item of items) {
    if (JEWELLERY_SLOTS.includes(item.slot) && !jewelleryOwned(item)) {
      throw new Error(`"${item.name || item.item_id}" is not owned — buy or design it first.`)
    }
  }
  const result = await api<{ items?: unknown[] }>('/api/identity/outfit', {
    method: 'PUT',
    body: JSON.stringify({ items }),
  })
  return normalizeAvatarOutfit(result)
}

export async function clearAvatarOutfitSlot(slot: AvatarOutfitSlot): Promise<void> {
  await api(`/api/identity/outfit/${encodeURIComponent(slot)}`, { method: 'DELETE' })
}

/**
 * Wearing an item replaces whatever is in its slot. A dress occupies the top and bottom slots, so putting one on
 * removes a worn top and bottom, and putting a top or bottom on removes a worn dress. Outer layers, shoes, bags and
 * jewellery are unaffected.
 */
export function upsertAvatarOutfitItem(items: AvatarOutfitItem[], item: AvatarOutfitItem): AvatarOutfitItem[] {
  const displaced: readonly AvatarOutfitSlot[] = item.slot === 'dress' ? ['dress', 'top', 'bottom']
    : item.slot === 'top' || item.slot === 'bottom' ? [item.slot, 'dress']
      : [item.slot]
  return [...items.filter(existing => !displaced.includes(existing.slot)), item]
}

export function wyaGarmentToOutfitItem(item: WardrobeItem): AvatarOutfitItem {
  const kind = garmentKind(item.category)
  const requested = String((item as WardrobeItem & { subcategory?: string }).subcategory || item.category || '').toLowerCase()
  const slot: AvatarOutfitSlot = kind === 'skirt' ? 'bottom'
    : kind === 'accessory'
      ? (requested.includes('ring') ? 'ring' : requested.includes('earring') ? 'earrings' : requested.includes('bracelet') ? 'bracelet' : requested.includes('watch') ? 'watch' : 'necklace')
      : kind === 'top' || kind === 'outer' || kind === 'dress' || kind === 'bottom' || kind === 'shoes' || kind === 'bag'
        ? kind : 'top'
  return {
    slot,
    source: 'wya',
    item_id: item.item_id,
    name: item.name ?? item.item_id,
    category: item.category ?? kind,
    color: item.color,
    preview_url: item.image_url,
    asset_url: item.representation?.model_url ?? undefined,
    metadata: {
      kind,
      fabric: item.fabric ?? null,
      brand: item.brand ?? null,
      fidelity: item.representation?.fidelity ?? null,
    },
  }
}

export function velarisDesignToOutfitItem(design: VelarisDesignSummary): AvatarOutfitItem {
  const requested = typeof design.jewelry_type === 'string' ? design.jewelry_type.toLowerCase() : ''
  const slot: AvatarOutfitSlot = requested === 'ring' || requested === 'earrings' || requested === 'bracelet' || requested === 'watch'
    ? requested
    : 'necklace'
  const itemId = design.id || `velaris-${slot}-${design.gemstone ?? 'stone'}-${design.metal ?? 'metal'}`
  return {
    slot,
    source: 'velaris',
    item_id: itemId,
    name: design.name ?? `${slot[0].toUpperCase()}${slot.slice(1)} design`,
    category: requested || slot,
    color: design.metal,
    owned: true,
    metadata: {
      gemstone: design.gemstone ?? null,
      metal: design.metal ?? null,
      carat: design.carat ?? null,
      shape: design.shape ?? null,
      mesh_generated: true,
      design_id: design.id ?? null,
    },
  }
}

export interface JewellerySuggestion {
  metal: string
  gemstone: string
  reason: string
}

const WARM_WORDS = ['gold', 'amber', 'yellow', 'warm', 'bronze', 'copper', 'rose', 'red', 'orange', 'burgundy']
const COOL_WORDS = ['silver', 'blue', 'cool', 'grey', 'gray', 'mint', 'teal', 'green', 'violet', 'purple', 'lavender']

/**
 * A deterministic VELARIS suggestion grounded in what is actually worn: warm
 * outfit colours pair with rose/yellow gold and warm stones, cool colours
 * with white gold/platinum and cool stones. Neutrals fall back to platinum
 * with a diamond, which reads correctly against almost anything.
 */
export function suggestJewelleryForOutfit(items: readonly AvatarOutfitItem[]): JewellerySuggestion | null {
  const clothing = items.filter(item => !JEWELLERY_SLOTS.includes(item.slot))
  if (!clothing.length) return null
  const words = clothing
    .map(item => `${item.color ?? ''} ${item.name ?? ''} ${item.category ?? ''}`.toLowerCase())
    .join(' ')
  const warm = WARM_WORDS.some(word => words.includes(word))
  const cool = COOL_WORDS.some(word => words.includes(word))
  if (warm && !cool) {
    return { metal: 'rose gold', gemstone: words.includes('red') || words.includes('burgundy') ? 'ruby' : 'diamond', reason: 'Your warm-toned outfit pairs best with rose gold.' }
  }
  if (cool && !warm) {
    return { metal: 'white gold', gemstone: words.includes('blue') ? 'sapphire' : words.includes('green') || words.includes('teal') || words.includes('mint') ? 'emerald' : 'diamond', reason: 'Your cool-toned outfit pairs best with white gold.' }
  }
  return { metal: 'platinum', gemstone: 'diamond', reason: 'A neutral platinum and diamond piece works with this outfit.' }
}

const SLOT_ORDER: Record<AvatarOutfitSlot, number> = {
  bottom: 0, dress: 1, top: 2, outer: 3, shoes: 4, bag: 5, necklace: 6, earrings: 7, bracelet: 8, watch: 9, ring: 10,
}

export function avatarOutfitPieces(items: AvatarOutfitItem[]): AvatarOutfitPiece[] {
  return [...items]
    .sort((a, b) => (SLOT_ORDER[a.slot] ?? 99) - (SLOT_ORDER[b.slot] ?? 99))
    .map(item => {
      const kind = JEWELLERY_SLOTS.includes(item.slot) ? 'accessory'
        : item.slot === 'bottom' ? 'bottom'
          : item.slot === 'shoes' ? 'shoes'
            : item.slot === 'bag' ? 'bag'
              : item.slot === 'outer' ? 'outer'
                : item.slot === 'dress' ? 'dress'
                  : 'top'
      return {
        kind,
        slot: item.slot,
        color: item.color,
        name: item.name,
        image_url: item.preview_url,
        asset_url: item.asset_url,
        fabric: typeof item.metadata.fabric === 'string' ? item.metadata.fabric : undefined,
        easeMetres: typeof item.metadata.ease_metres === 'number' ? item.metadata.ease_metres : undefined,
      }
    })
}
