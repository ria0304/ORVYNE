import { describe, expect, it } from 'vitest'
import {
  avatarOutfitPieces,
  normalizeAvatarOutfit,
  suggestJewelleryForOutfit,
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

    const watch = velarisDesignToOutfitItem({
      id: 'design-watch',
      jewelry_type: 'watch',
      gemstone: 'diamond',
      metal: 'white gold',
    })
    expect(watch.slot).toBe('watch')
    expect(watch.category).toBe('watch')

    const replacement: AvatarOutfitItem = { ...garment, item_id: 'coat-2', name: 'New coat' }
    expect(upsertAvatarOutfitItem([garment, jewellery], replacement)).toEqual([jewellery, replacement])
  })

  it('a dress displaces a worn top and bottom, and they displace it', () => {
    const base = { source: 'wya' as const, category: '', metadata: {} }
    const top: AvatarOutfitItem = { ...base, slot: 'top', item_id: 't', name: 'Tee' }
    const bottom: AvatarOutfitItem = { ...base, slot: 'bottom', item_id: 'b', name: 'Jeans' }
    const outer: AvatarOutfitItem = { ...base, slot: 'outer', item_id: 'o', name: 'Coat' }
    const shoes: AvatarOutfitItem = { ...base, slot: 'shoes', item_id: 's', name: 'Boots' }
    const dress: AvatarOutfitItem = { ...base, slot: 'dress', item_id: 'd', name: 'Dress' }
    const withDress = upsertAvatarOutfitItem([top, bottom, outer, shoes], dress)
    expect(withDress.map(i => i.item_id).sort()).toEqual(['d', 'o', 's'])
    expect(upsertAvatarOutfitItem(withDress, top).map(i => i.item_id).sort()).toEqual(['o', 's', 't'])
    expect(upsertAvatarOutfitItem(withDress, bottom).map(i => i.item_id).sort()).toEqual(['b', 'o', 's'])
    expect(upsertAvatarOutfitItem([top], outer).map(i => i.item_id).sort()).toEqual(['o', 't'])
  })

  it('suggests jewellery from the colours actually worn', () => {
    const base = { source: 'wya' as const, metadata: {} }
    const warm: AvatarOutfitItem = { ...base, slot: 'dress', item_id: 'd', name: 'Burgundy dress', category: 'Dress', color: 'burgundy' }
    expect(suggestJewelleryForOutfit([warm])).toMatchObject({ metal: 'rose gold', gemstone: 'ruby' })

    const cool: AvatarOutfitItem = { ...base, slot: 'top', item_id: 't', name: 'Blue tee', category: 'Top', color: 'blue' }
    expect(suggestJewelleryForOutfit([cool])).toMatchObject({ metal: 'white gold', gemstone: 'sapphire' })

    const neutral: AvatarOutfitItem = { ...base, slot: 'top', item_id: 'n', name: 'White tee', category: 'Top', color: 'white' }
    expect(suggestJewelleryForOutfit([neutral])).toMatchObject({ metal: 'platinum', gemstone: 'diamond' })

    const ringOnly: AvatarOutfitItem = { ...base, slot: 'ring', item_id: 'r', name: 'Ring', category: 'ring', color: 'gold' }
    expect(suggestJewelleryForOutfit([ringOnly])).toBeNull()
    expect(suggestJewelleryForOutfit([])).toBeNull()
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
