import { describe, expect, it } from 'vitest'
import {
  avatarOutfitPieces,
  normalizeAvatarOutfit,
  upsertAvatarOutfitItem,
  velarisDesignToOutfitItem,
  wyaGarmentToOutfitItem,
  type AvatarOutfitItem,
} from './avatarOutfit'

describe('avatarOutfit', () => {
  it('normalizes server state and rejects duplicate slots', () => {
    const items = normalizeAvatarOutfit({
      items: [
        { slot: 'top', item_id: 'tee', source: 'wya', metadata: { fabric: 'cotton' } },
        { slot: 'top', item_id: 'other' },
        { slot: 'ring', item_id: 'ring', source: 'velaris', color: 'gold' },
      ],
    })
    expect(items.map(item => item.item_id)).toEqual(['tee', 'ring'])
    expect(items[0].source).toBe('wya')
    expect(items[0].metadata.fabric).toBe('cotton')
  })

  it('maps WYA garments and VELARIS designs into durable slots', () => {
    const garment = wyaGarmentToOutfitItem({
      item_id: ' coat-1',
      name: 'Navy coat',
      category: 'Outerwear',
      color: 'navy',
      representation: {
        item_id: 'coat-1',
        fidelity: 'procedural',
        fidelity_label: 'Procedural',
        garment_kind: 'outer',
        category: 'Outerwear',
        detail: {},
        stale: false,
        physically_accurate_fit: false,
        model_url: '/api/wardrobe/3d/coat-1/model',
      },
    })
    expect(garment.slot).toBe('outer')
    expect(garment.asset_url).toBe('/api/wardrobe/3d/coat-1/model')

    const jewellery = velarisDesignToOutfitItem({
      id: 'design-1',
      jewelry_type: 'pendant',
      gemstone: 'ruby',
      metal: 'rose gold',
    })
    expect(jewellery.slot).toBe('necklace')
    expect(jewellery.metadata.gemstone).toBe('ruby')

    const replacement: AvatarOutfitItem = { ...garment, item_id: 'coat-2', name: 'New coat' }
    expect(upsertAvatarOutfitItem([garment, jewellery], replacement)).toEqual([jewellery, replacement])
  })

  it('converts equipped items to procedural avatar pieces', () => {
    const pieces = avatarOutfitPieces([
      wyaGarmentToOutfitItem({ item_id: 'boots', category: 'Shoes', color: 'black' }),
      velarisDesignToOutfitItem({ jewelry_type: 'earrings', metal: 'silver' }),
    ])
    expect(pieces.map(piece => piece.kind)).toEqual(['shoes', 'accessory'])
    expect(pieces[0].color).toBe('black')
    expect(pieces[1].color).toBe('silver')
  })
})
