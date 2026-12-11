import { describe, expect, it } from 'vitest'
import {
  assignToSlot, consumeSlot, createInventoryItem, HOTBAR_SIZE,
  matchesInventoryFilter, normalizeInventorySlots, returnItemToSlots,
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
  const mount = 'starter'
  const base = { latest: mount, mountSnapshot: mount, fallback: null, syncState: 'pending' as const }

  it('applies the server snapshot when nothing changed while loading', () => {
    expect(shouldApplyServerInventory(base)).toBe(true)
    expect(shouldApplyServerInventory({ ...base, latest: '' })).toBe(true)
  })

  it('keeps a local edit made while the first response was in flight', () => {
    expect(shouldApplyServerInventory({ ...base, latest: 'wardrobe-in-slot-0' })).toBe(false)
  })

  it('keeps edits over a failed-load fallback but applies an untouched fallback', () => {
    expect(shouldApplyServerInventory({ ...base, syncState: 'blocked', fallback: mount })).toBe(true)
    expect(shouldApplyServerInventory({ ...base, syncState: 'blocked', fallback: mount, latest: 'wardrobe-in-slot-0' })).toBe(false)
  })
})
