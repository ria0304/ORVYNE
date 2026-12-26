/**
 * Saved jewellery sets: a named combination of jewellery-slot pieces.
 *
 * Sets are stored as ordinary outfit presets tagged `jewellery-set`, so the
 * existing durable preset API owns persistence. These helpers stay pure: pick
 * the jewellery pieces out of a look, build a set payload, and turn a saved
 * set back into a wearable look that keeps the clothing already worn.
 */
import type { Look, LookItem } from '../game/state/types'

export const JEWELLERY_SLOTS = ['necklace', 'earrings', 'ring', 'bracelet', 'watch'] as const
export type JewellerySlot = (typeof JEWELLERY_SLOTS)[number]
export const JEWELLERY_SET_TAG = 'jewellery-set'

export interface JewellerySetItem {
  item_id: string
  name?: string
  category?: string
  slot?: string
  color?: string
  fabric?: string
  /** Wire shape: presets round-trip extra server fields untouched. */
  [key: string]: unknown
}

export interface JewellerySet {
  outfit_id: string
  name: string
  items: JewellerySetItem[]
  wear_count?: number
}

export function isJewellerySlot(slot: unknown): slot is JewellerySlot {
  return typeof slot === 'string' && (JEWELLERY_SLOTS as readonly string[]).includes(slot)
}

/** The jewellery pieces of a look, one per slot (the last piece wins). */
export function jewelleryItemsOf(look: Look | null | undefined): LookItem[] {
  if (!look) return []
  const bySlot = new Map<string, LookItem>()
  for (const item of look.items) {
    if (isJewellerySlot(item.slot)) bySlot.set(item.slot, item)
  }
  return JEWELLERY_SLOTS.flatMap(slot => {
    const item = bySlot.get(slot)
    return item ? [item] : []
  })
}

/** Outfit-preset payload for the current jewellery, or null when incomplete. */
export function setPayloadFromLook(
  look: Look | null | undefined,
  name: string,
): { name: string; tags: string[]; items: JewellerySetItem[] } | null {
  const label = name.trim()
  const items = jewelleryItemsOf(look)
  if (!label || items.length === 0) return null
  return {
    name: label,
    tags: [JEWELLERY_SET_TAG],
    items: items.map(item => ({
      item_id: item.item_id,
      name: item.name,
      category: item.category,
      slot: item.slot,
      color: item.color,
      fabric: item.fabric,
    })),
  }
}

/** A wearable look from a saved set: the set's jewellery over the current clothing. */
export function lookFromJewellerySet(set: JewellerySet, worn: Look | null): Look {
  const clothing = (worn?.items ?? []).filter(item => !isJewellerySlot(item.slot))
  const jewellery = set.items.flatMap<LookItem>(item => {
    if (!isJewellerySlot(item.slot)) return []
    return [{
      slot: item.slot,
      category: item.category ?? 'jewellery',
      item_id: item.item_id,
      name: item.name ?? 'Jewellery piece',
      color: item.color ?? '#d8b98a',
      fabric: item.fabric,
      source: 'velaris',
    }]
  })
  return {
    id: `set-${set.outfit_id}`,
    name: set.name,
    note: 'Saved jewellery set.',
    items: [...clothing, ...jewellery],
  }
}
