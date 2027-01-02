import { normalizeAvatarOutfit, type AvatarOutfitItem } from './avatarOutfit'

export type SavedLookItem = Record<string, unknown> & { kind?: string }

export interface LookGarment {
  id?: string | number
  item_id?: string
  name?: string
  category?: string
  color?: string
  fabric?: string
  brand?: string
  image_url?: string
  sustainability_score?: number
}

export interface SavedLook {
  look_id: string
  name: string
  garment_type: string
  items: SavedLookItem[]
  rating?: number | null
  created_at: string
  version?: number
}

export const savedLookOutfit = (look: SavedLook): AvatarOutfitItem[] =>
  normalizeAvatarOutfit({
    items: (Array.isArray(look.items) ? look.items : []).filter(item => item?.kind === 'avatar_outfit'),
  })

export const savedLookGarment = (look: SavedLook): SavedLookItem | null =>
  (Array.isArray(look.items) ? look.items : []).find(item => item?.kind === 'wya_garment') ?? null

export const savedLookPreviewUrl = (look: SavedLook): string | undefined => {
  const preview = (Array.isArray(look.items) ? look.items : []).find(item => item?.kind === 'tryon_preview')
  return typeof preview?.url === 'string' && preview.url ? preview.url : undefined
}

export const savedLookJewellery = (look: SavedLook): SavedLookItem | null =>
  (Array.isArray(look.items) ? look.items : []).find(item => item?.kind === 'velaris_design') ?? null

export const savedLookSummary = (look: SavedLook): string => {
  const outfit = savedLookOutfit(look)
  const parts = [
    outfit.length ? `${outfit.length} worn ${outfit.length === 1 ? 'piece' : 'pieces'}` : null,
    savedLookGarment(look) ? 'WYA garment' : null,
    savedLookPreviewUrl(look) ? 'TryOn preview' : null,
    savedLookJewellery(look) ? 'jewellery' : null,
  ].filter((part): part is string => Boolean(part))
  return parts.length ? parts.join(' · ') : 'No wearable items'
}

/** Build the items payload for a look saved from TryOn: the selected garment plus the currently worn avatar outfit. */
export function tryOnLookItems(
  garment: LookGarment | null,
  outfit: readonly AvatarOutfitItem[],
  tryOnUrl?: string | null,
): SavedLookItem[] {
  const items: SavedLookItem[] = []
  if (garment) {
    items.push({
      kind: 'wya_garment',
      item_id: String(garment.id ?? garment.item_id ?? ''),
      name: garment.name,
      category: garment.category,
      color: garment.color,
      fabric: garment.fabric,
      brand: garment.brand,
      image_url: garment.image_url,
      sustainability_score: garment.sustainability_score,
    })
  }
  if (tryOnUrl) items.push({ kind: 'tryon_preview', url: tryOnUrl, category: garment?.category })
  for (const item of outfit) {
    items.push({ kind: 'avatar_outfit', ...item, metadata: { ...item.metadata, source: item.source } })
  }
  return items
}
