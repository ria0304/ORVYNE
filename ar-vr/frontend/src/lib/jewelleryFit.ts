import type { AttachPoint } from './garmentFit'

/**
 * VELARIS jewellery attachment (per slot).
 *
 * Each jewellery type gets its own attachment transform: which avatar joint
 * it rides on (earrings/necklace on the head pivot, ring/bracelet/watch on
 * the arm/wrist pivot) and where that pivot-relative position sits. The shared
 * outfit mapping keeps the slot; this table is what actually places the
 * meshes, so every jewellery type is fitted anatomically instead of falling
 * through the generic accessory branch.
 */

export const JEWELLERY_SLOT_TYPES = ['necklace', 'ring', 'earrings', 'bracelet', 'watch'] as const

export type JewellerySlotType = (typeof JEWELLERY_SLOT_TYPES)[number]

export interface JewelleryAttachment {
  slot: JewellerySlotType
  attach: AttachPoint
  /** Attach-parent (pivot) relative position in metres. */
  position: [number, number, number]
  /** Target longest dimension in metres when fitting a GLB asset. */
  targetSize: number
}

export const JEWELLERY_ATTACHMENTS: Record<JewellerySlotType, JewelleryAttachment> = {
  necklace: { slot: 'necklace', attach: 'head', position: [0, -0.06, 0.12], targetSize: 0.22 },
  ring: { slot: 'ring', attach: 'arm-right', position: [0, -0.5, 0], targetSize: 0.05 },
  earrings: { slot: 'earrings', attach: 'head', position: [0, -0.03, 0], targetSize: 0.055 },
  bracelet: { slot: 'bracelet', attach: 'arm-right', position: [0, -0.4, 0], targetSize: 0.15 },
  watch: { slot: 'watch', attach: 'arm-right', position: [0, -0.33, 0], targetSize: 0.09 },
}

export const isJewellerySlot = (value: unknown): value is JewellerySlotType =>
  typeof value === 'string' && (JEWELLERY_SLOT_TYPES as readonly string[]).includes(value)

/** Earrings exist per side; their in-plane offset comes from the head anchor. */
export function earringSides(): [-1, 1] {
  return [-1, 1]
}

/** Ownership check for wearing a jewellery item: it must be owned. */
export function jewelleryOwned(item: { owned?: boolean | null; ownership?: string }): boolean {
  if (item.owned === true) return true
  if (item.ownership === 'gateway' || item.ownership === 'external') return true
  return false
}

export function assertJewelleryOwnership(item: { owned?: boolean | null; ownership?: string; name?: string }): void {
  if (!jewelleryOwned(item)) {
    throw new Error(`"${item.name ?? 'This piece'}" is not owned — buy or design it first.`)
  }
}
