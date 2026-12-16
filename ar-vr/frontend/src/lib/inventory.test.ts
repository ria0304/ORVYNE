import { describe, expect, it } from 'vitest'
import {
  assignToSlot, consumeSlot, createInventoryItem, HOTBAR_SIZE,
  matchesInventoryFilter, nextInventoryRevision, normalizeInventorySlots, ownedPlaceableItems, returnItemToSlots,
  shouldApplyServerInventory, starterInventory, STORAGE_SIZE, transferSlot,
} from './inventory'

describe('inventory stacks', () => {
  it('starts with the nine-slot furniture hotbar', () => {
    const slots = starterInventory()
    expect(slots).toHaveLength(HOTBAR_SIZE)
    expect(slots[0]?.id).toBe('lamp')
    expect(slots.slice(6).every(slot => slot === null)).toBe(true)
  })

  it('stacks matching items and consumes one at a time', () => {
    const item = createInventoryItem('material-wood')
    let slots = assignToSlot(starterInventory(), 8, item)
    slots = assignToSlot(slots, 8, createInventoryItem('material-wood'))
    expect(slots[8]?.quantity).toBe(2)
    slots = consumeSlot(slots, 8)
    expect(slots[8]?.quantity).toBe(1)
    slots = consumeSlot(slots, 8)
    expect(slots[8]).toBeNull()
  })

  it('returns removed furniture to an existing stack or first empty slot', () => {
    const slots = starterInventory()
    const stacked = returnItemToSlots(slots, createInventoryItem('lamp'))
    expect(stacked.slot).toBe(0)
    expect(stacked.slots[0]?.quantity).toBe(2)
    const fresh = returnItemToSlots(slots, createInventoryItem('storage-box'))
    expect(fresh.slot).toBe(6)
    expect(fresh.slots[6]?.id).toBe('storage-box')
  })

  it('transfers items between hotbar and storage without cloning', () => {
    const hotbar = starterInventory()
    const storage = Array.from({ length: STORAGE_SIZE }, () => null)
    const result = transferSlot(hotbar, 0, storage, 3)
    expect(result.from[0]).toBeNull()
    expect(result.to[3]?.id).toBe('lamp')
    expect(result.to.filter(Boolean)).toHaveLength(1)
  })

  it('normalizes unknown persisted entries safely', () => {
    const slots = normalizeInventorySlots([
      { id: 'wya-garment', quantity: 3, metadata: { name: 'Linen coat' } },
      null,
      { id: 'not-in-catalog', quantity: 2 },
    ], HOTBAR_SIZE)
    expect(slots).toHaveLength(HOTBAR_SIZE)
    expect(slots[0]?.label).toBe('WYA garment')
    expect(slots[0]?.quantity).toBe(3)
    expect(slots[0]?.metadata.name).toBe('Linen coat')
    expect(slots[1]).toBeNull()
    expect(slots[2]?.placeable).toBe(false)
  })

  it('filters by category and query', () => {
    const garment = createInventoryItem('wya-garment')
    const lamp = createInventoryItem('lamp')
    expect(matchesInventoryFilter(garment, 'clothing', 'wya')).toBe(true)
    expect(matchesInventoryFilter(garment, 'furniture', '')).toBe(false)
    expect(matchesInventoryFilter(lamp, 'all', 'lamp')).toBe(true)
  })
})

describe('initial inventory load', () => {
  it('only advances the revision when content actually changes', () => {
    const start = { revision: 0, content: '' }
    const first = nextInventoryRevision(start, 'starter')
    expect(first.revision).toBe(1)
    expect(nextInventoryRevision(first, 'starter')).toBe(first)
    expect(nextInventoryRevision(first, 'wardrobe-in-slot-0').revision).toBe(2)
  })

  it('applies the server snapshot when the inventory did not change while loading', () => {
    expect(shouldApplyServerInventory({ requestRevision: 3, currentRevision: 3 })).toBe(true)
  })

  it('keeps a local edit made while the first response was in flight', () => {
    expect(shouldApplyServerInventory({ requestRevision: 3, currentRevision: 4 })).toBe(false)
  })
})

describe('owned placeables (purchased furniture reaches the home build)', () => {
  const products = [
    { id: 'mall-flora-0', name: 'Fern in pot', category: 'home_decor', subcategory: 'decor', destination: 'batisse' },
    { id: 'mall-home-0', name: 'Linen throw', category: 'home_decor', subcategory: 'decor', destination: 'batisse' },
    { id: 'mall-denim-2', name: 'Thread tee', category: 'clothing', subcategory: 'top', destination: 'tryon' },
  ]

  it('resolves owned mall rows into placeable inventory ids', () => {
    const owned = ownedPlaceableItems(
      [{ item_id: 'mall:mall-flora-0', quantity: 1 }, { item_id: 'mall:mall-denim-2', quantity: 2 }],
      products,
    )
    // Clothing is not placeable; only the owned plant is listed.
    expect(owned).toHaveLength(1)
    expect(owned[0]).toMatchObject({ productId: 'mall-flora-0', name: 'Fern in pot', inventoryId: 'mall-plant', quantity: 1 })
  })

  it('merges duplicates, skips unknown products and zero quantities', () => {
    const owned = ownedPlaceableItems(
      [
        { item_id: 'mall:mall-flora-0', quantity: 2 },
        { item_id: 'mall:mall-flora-0', quantity: 1 },
        { item_id: 'mall:mall-home-0', quantity: 0 },
        { item_id: 'mall:never-sold', quantity: 4 },
        { item_id: 'wya:custom-garment', quantity: 1 },
      ],
      products,
    )
    expect(owned).toHaveLength(1)
    expect(owned[0].inventoryId).toBe('mall-plant')
    expect(owned[0].quantity).toBe(3)
  })
})
