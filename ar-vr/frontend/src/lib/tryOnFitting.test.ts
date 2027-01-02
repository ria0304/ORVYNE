import { describe, expect, it } from 'vitest'
import { avatarOutfitPieces, upsertAvatarOutfitItem, wyaGarmentToOutfitItem, type AvatarOutfitItem } from './avatarOutfit'
import { buildFitting, buildItemFitting } from './tryOnFitting'
import type { WardrobeItem } from './wardrobe3d'

const garment = (over: Partial<WardrobeItem> = {}): WardrobeItem => ({ item_id: 'g1', name: 'Linen shirt', category: 'shirt', color: 'white', ...over } as WardrobeItem)
const worn = (over: Partial<AvatarOutfitItem> = {}): AvatarOutfitItem => ({
  slot: 'top', source: 'wya', item_id: 'old', name: 'Old tee', category: 'top', metadata: {}, ...over,
})

describe('buildFitting', () => {
  it('shows the current outfit unchanged when nothing is selected', () => {
    const current = [worn()]
    const f = buildFitting(current, null)
    expect(f).toEqual({ outfit: current, candidate: null, status: 'none', displaced: [], replaces: null })
    expect(f.outfit).not.toBe(current)
  })
  it('tries a garment on top of what is worn without touching the worn list', () => {
    const current = [worn(), worn({ slot: 'shoes', item_id: 's1', name: 'Boots' })]
    const f = buildFitting(current, garment())
    expect(f.status).toBe('trying')
    expect(f.candidate?.item_id).toBe('g1')
    expect(f.outfit.map(i => i.item_id).sort()).toEqual(['g1', 's1'])
    expect(f.replaces?.item_id).toBe('old')
    expect(current).toHaveLength(2)
    expect(current[0].item_id).toBe('old')
  })
  it('adds to an empty slot without replacing anything', () => {
    const f = buildFitting([worn({ slot: 'shoes', item_id: 's1' })], garment())
    expect(f.replaces).toBeNull()
    expect(f.outfit).toHaveLength(2)
  })
  it('reports a garment that is already worn', () => {
    const f = buildFitting([worn({ item_id: 'g1', name: 'Linen shirt' })], garment())
    expect(f.status).toBe('worn')
    expect(f.replaces).toBeNull()
    expect(f.outfit).toHaveLength(1)
  })
  it('treats the same id from another source as a different item', () => {
    const f = buildFitting([worn({ item_id: 'g1', source: 'custom' })], garment())
    expect(f.status).toBe('trying')
    expect(f.replaces?.source).toBe('custom')
  })
  it('maps categories to the right slot', () => {
    expect(buildFitting([], garment({ category: 'sneakers' })).candidate?.slot).toBe('shoes')
    expect(buildFitting([], garment({ category: 'jeans' })).candidate?.slot).toBe('bottom')
    expect(buildFitting([], garment({ category: 'evening dress' })).candidate?.slot).toBe('dress')
  })
  it('a dress shows the top and bottom coming off', () => {
    const f = buildFitting([worn(), worn({ slot: 'bottom', item_id: 'b1', name: 'Jeans' })], garment({ item_id: 'd1', category: 'dress' }))
    expect(f.displaced.map(i => i.item_id).sort()).toEqual(['b1', 'old'])
    expect(f.outfit.map(i => i.item_id)).toEqual(['d1'])
  })
  it('fits jewellery without disturbing clothes', () => {
    const ring: AvatarOutfitItem = { slot: 'ring', source: 'velaris', item_id: 'v1', name: 'Ruby ring', category: 'ring', metadata: {} }
    const f = buildItemFitting([worn()], ring)
    expect(f.status).toBe('trying')
    expect(f.displaced).toEqual([])
    expect(f.outfit.map(i => i.item_id).sort()).toEqual(['old', 'v1'])
    expect(buildItemFitting([ring], ring).status).toBe('worn')
    expect(buildItemFitting([worn()], null).status).toBe('none')
  })
})

describe('one avatar across WYA, TryOn and VELARIS', () => {
  it('draws the same pieces for the same garment whichever service previews it, and matches what Wear saves', () => {
    const current = [worn(), worn({ slot: 'shoes', item_id: 's1', name: 'Boots' })]
    const g = garment()
    const wyaPreview = avatarOutfitPieces(buildFitting(current, g).outfit)
    const tryOnPreview = avatarOutfitPieces(buildItemFitting(current, wyaGarmentToOutfitItem(g)).outfit)
    const saved = avatarOutfitPieces(upsertAvatarOutfitItem(current, wyaGarmentToOutfitItem(g)))
    expect(wyaPreview).toEqual(tryOnPreview)
    expect(wyaPreview).toEqual(saved)
  })
  it('previews nothing different from the saved outfit when no garment is selected', () => {
    const current = [worn()]
    expect(avatarOutfitPieces(buildFitting(current, null).outfit)).toEqual(avatarOutfitPieces(current))
  })
})
