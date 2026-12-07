import type { WardrobeItem } from './wardrobe3d'
import {
  upsertAvatarOutfitItem, wyaGarmentToOutfitItem,
  type AvatarOutfitItem,
} from './avatarOutfit'

/**
 * TryOn fitting on the user's own saved avatar.
 *
 * Honest scope: the fit is the same parametric avatar the world and Avatar Studio draw, wearing a garment of the
 * right type and colour. It is not a cloth simulation and does not use the garment photo; the photo-based preview
 * from the TryOn service is a separate, image-only result.
 *
 * The preview outfit is built with `upsertAvatarOutfitItem`, the exact rule equipping uses, so what the fitting
 * room shows is what "Wear" saves.
 */
export type FittingStatus = 'none' | 'trying' | 'worn'

export interface Fitting {
  /** The outfit to draw: what the avatar wears now, with the selected garment tried on top. */
  outfit: AvatarOutfitItem[]
  /** The item being tried, or null when nothing is selected. */
  candidate: AvatarOutfitItem | null
  status: FittingStatus
  /** The garment the candidate would replace in the same slot, if any other item is worn there. */
  replaces: AvatarOutfitItem | null
}

export function buildFitting(worn: readonly AvatarOutfitItem[], garment: WardrobeItem | null): Fitting {
  if (!garment) return { outfit: [...worn], candidate: null, status: 'none', replaces: null }
  const candidate = wyaGarmentToOutfitItem(garment)
  const inSlot = worn.find(item => item.slot === candidate.slot) ?? null
  const alreadyWorn = !!inSlot && inSlot.source === candidate.source && inSlot.item_id === candidate.item_id
  return {
    outfit: alreadyWorn ? [...worn] : upsertAvatarOutfitItem([...worn], candidate),
    candidate,
    status: alreadyWorn ? 'worn' : 'trying',
    replaces: inSlot && !alreadyWorn ? inSlot : null,
  }
}
