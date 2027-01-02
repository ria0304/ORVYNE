import { describe, expect, it } from 'vitest'
import type { AvatarOutfitItem } from './avatarOutfit'
import {
  savedLookGarment, savedLookJewellery, savedLookOutfit, savedLookPreviewUrl,
  savedLookSummary, tryOnLookItems, type SavedLook,
} from './looks'

const outfit: AvatarOutfitItem[] = [
  { slot: 'top', source: 'wya', item_id: 'tee', name: 'White Tee', category: 'Tops', color: '#fff', metadata: {} },
  { slot: 'bottom', source: 'wya', item_id: 'jeans', name: 'Jeans', category: 'Bottoms', color: '#123', metadata: {} },
]

const look: SavedLook = {
  look_id: 'look-1',
  name: 'Gallery opening',
  garment_type: 'top',
  created_at: '2026-12-12T10:00:00Z',
  items: [
    { kind: 'wya_garment', item_id: 'tee', name: 'White Tee' },
    { kind: 'tryon_preview', url: 'https://example.test/tryon.png' },
    { kind: 'velaris_design', gemstone: 'diamond', metal: 'gold' },
    ...outfit.map(item => ({ kind: 'avatar_outfit', ...item })),
  ],
}

describe('saved looks', () => {
  it('extracts wearable avatar outfit items from a saved look', () => {
    expect(savedLookOutfit(look).map(item => item.slot)).toEqual(['top', 'bottom'])
  })

  it('extracts garment, TryOn preview and jewellery parts', () => {
    expect(savedLookGarment(look)?.item_id).toBe('tee')
    expect(savedLookPreviewUrl(look)).toBe('https://example.test/tryon.png')
    expect(savedLookJewellery(look)?.gemstone).toBe('diamond')
  })

  it('summarises what is wearable', () => {
    expect(savedLookSummary(look)).toBe('2 worn pieces · WYA garment · TryOn preview · jewellery')
    expect(savedLookSummary({ ...look, items: [] })).toBe('No wearable items')
  })

  it('builds a save payload from the selected garment and current outfit', () => {
    const items = tryOnLookItems(
      { id: 'tee', name: 'White Tee', category: 'Tops', color: 'white', image_url: 'https://example.test/tee.png' },
      outfit,
      'https://example.test/tryon.png',
    )
    expect(items.map(item => item.kind)).toEqual(['wya_garment', 'tryon_preview', 'avatar_outfit', 'avatar_outfit'])
    expect(items[0].item_id).toBe('tee')
    expect(items[1].url).toBe('https://example.test/tryon.png')
  })

  it('omits missing optional parts instead of inventing them', () => {
    const items = tryOnLookItems(null, [], null)
    expect(items).toEqual([])
  })
})
