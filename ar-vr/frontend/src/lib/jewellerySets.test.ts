import { describe, expect, it } from 'vitest'
import type { Look } from '../game/state/types'
import {
  JEWELLERY_SET_TAG,
  jewelleryItemsOf,
  lookFromJewellerySet,
  setPayloadFromLook,
} from './jewellerySets'

const look: Look = {
  id: 'worn',
  name: 'Worn look',
  note: '',
  items: [
    { slot: 'top', category: 'top', item_id: 'top-1', name: 'Linen shirt', color: '#ffffff' },
    { slot: 'necklace', category: 'jewellery', item_id: 'neck-1', name: 'Gold chain', color: '#d4af37' },
    { slot: 'ring', category: 'jewellery', item_id: 'ring-1', name: 'Opal ring', color: '#a8e6cf' },
    { slot: 'watch', category: 'jewellery', item_id: 'watch-1', name: 'Gold watch', color: '#d4af37' },
  ],
}

describe('jewellery sets', () => {
  it('keeps only jewellery pieces, ordered by slot', () => {
    expect(jewelleryItemsOf(look).map(item => item.item_id)).toEqual(['neck-1', 'ring-1', 'watch-1'])
    expect(jewelleryItemsOf(null)).toEqual([])
  })

  it('builds a tagged preset payload and refuses empty input', () => {
    const payload = setPayloadFromLook(look, '  Evening sparkle ')
    expect(payload?.name).toBe('Evening sparkle')
    expect(payload?.tags).toEqual([JEWELLERY_SET_TAG])
    expect(payload?.items.map(item => item.slot)).toEqual(['necklace', 'ring', 'watch'])
    expect(setPayloadFromLook(look, '   ')).toBeNull()
    expect(setPayloadFromLook({ ...look, items: [look.items[0]] }, 'Clothes only')).toBeNull()
  })

  it('applies a set over the clothing already worn', () => {
    const applied = lookFromJewellerySet(
      { outfit_id: 'fit-1', name: 'Sparkle', items: [{ item_id: 'ear-1', slot: 'earrings', name: 'Pearl drops' }] },
      look,
    )
    expect(applied.items.filter(item => item.slot === 'top')).toHaveLength(1)
    expect(applied.items.filter(item => item.slot === 'necklace')).toHaveLength(0)
    expect(applied.items.filter(item => item.slot === 'watch')).toHaveLength(0)
    expect(applied.items.find(item => item.slot === 'earrings')?.name).toBe('Pearl drops')
    expect(applied.name).toBe('Sparkle')
  })
})
