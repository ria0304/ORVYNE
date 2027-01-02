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
/**
 * Phase 2.1: TryOn's stand-in mannequin photo is retired from the UI. Garments are fitted on the player's saved
 * avatar, the same body used at home, on the street and in the mall. The gateway endpoint and the BatissePage
 * helpers remain only until the downstream stand-in path is deleted; flip this to re-enable the old preview.
 */
export const STAND_IN_PREVIEW_ENABLED = false

export type FittingStatus = 'none' | 'trying' | 'worn'

export interface Fitting {
  /** The outfit to draw: what the avatar wears now, with the selected garment tried on top. */
  outfit: AvatarOutfitItem[]
  /** The item being tried, or null when nothing is selected. */
  candidate: AvatarOutfitItem | null
  status: FittingStatus
  /** Worn items the candidate would take off (same slot, or a dress against a top/bottom). Empty when none. */
  displaced: AvatarOutfitItem[]
  /** The first displaced item, for one-line messages. */
  replaces: AvatarOutfitItem | null
}

/** Fit any outfit item (a WYA garment, a VELARIS design) on top of what is worn. */
export function buildItemFitting(worn: readonly AvatarOutfitItem[], candidate: AvatarOutfitItem | null): Fitting {
  if (!candidate) return { outfit: [...worn], candidate: null, status: 'none', displaced: [], replaces: null }
  const alreadyWorn = worn.some(item => item.slot === candidate.slot && item.source === candidate.source && item.item_id === candidate.item_id)
  if (alreadyWorn) return { outfit: [...worn], candidate, status: 'worn', displaced: [], replaces: null }
  const outfit = upsertAvatarOutfitItem([...worn], candidate)
  const displaced = worn.filter(item => !outfit.includes(item))
  return { outfit, candidate, status: 'trying', displaced, replaces: displaced[0] ?? null }
}

export function buildFitting(worn: readonly AvatarOutfitItem[], garment: WardrobeItem | null): Fitting {
  return buildItemFitting(worn, garment ? wyaGarmentToOutfitItem(garment) : null)
}
