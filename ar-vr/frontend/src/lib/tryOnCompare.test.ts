import { describe, expect, it } from 'vitest'
import {
  MAX_COMPARE_LOOKS, MAX_FITTED_LOOKS, addCompareLook, addFittedLook, bestFittedLook,
  fittedLookScore, rankFittedLooks, removeCompareLook, removeFittedLook,
  type CompareLook, type FittedCompareLook,
} from './tryOnCompare'

const look = (id: string, url = `/static/${id}.png`): CompareLook => ({ itemId: id, name: `Item ${id}`, url })

describe('tryOnCompare', () => {
  it('appends looks in order', () => {
    const looks = addCompareLook(addCompareLook([], look('a')), look('b'))
    expect(looks.map(l => l.itemId)).toEqual(['a', 'b'])
  })

  it('replaces a regenerated garment in place without duplicating', () => {
    const start = [look('a'), look('b')]
    const next = addCompareLook(start, look('a', '/static/a2.png'))
    expect(next.map(l => l.itemId)).toEqual(['a', 'b'])
    expect(next[0].url).toBe('/static/a2.png')
  })

  it('drops the oldest look once the tray is full', () => {
    let looks: CompareLook[] = []
    for (const id of ['a', 'b', 'c', 'd']) looks = addCompareLook(looks, look(id))
    expect(looks).toHaveLength(MAX_COMPARE_LOOKS)
    expect(looks.map(l => l.itemId)).toEqual(['b', 'c', 'd'])
  })

  it('ignores looks without an id or url and does not mutate input', () => {
    const start = [look('a')]
    expect(addCompareLook(start, { itemId: ' ', name: 'x', url: '/x.png' })).toEqual(start)
    expect(addCompareLook(start, { itemId: 'b', name: 'x', url: '' })).toEqual(start)
    expect(start).toHaveLength(1)
  })

  it('falls back to the id when the name is blank', () => {
    expect(addCompareLook([], { itemId: 'z', name: '  ', url: '/z.png' })[0].name).toBe('z')
  })

  it('removes a look by garment id', () => {
    expect(removeCompareLook([look('a'), look('b')], 'a').map(l => l.itemId)).toEqual(['b'])
    expect(removeCompareLook([look('a')], 'missing')).toHaveLength(1)
  })
})

describe('fitted-look comparison', () => {
  const fitted = (overrides: Partial<FittedCompareLook> = {}): FittedCompareLook => ({
    itemId: 'g1', name: 'Linen shirt', size: 'M', verdict: 'relaxed', easeCmBust: 6,
    easePreference: 'regular', suggestedSize: 'M', warnings: [],
    ...overrides,
  })

  it('refreshes the same garment+size instead of duplicating', () => {
    const start = [fitted(), fitted({ itemId: 'g2', name: 'Blazer' })]
    const next = addFittedLook(start, fitted({ verdict: 'close' }))
    expect(next).toHaveLength(2)
    expect(next[0].verdict).toBe('close')
    // A different size of the same garment is a different fit to compare.
    expect(addFittedLook(start, fitted({ size: 'L' }))).toHaveLength(3)
  })

  it('caps the tray and ignores entries without garment or size', () => {
    let looks: FittedCompareLook[] = []
    for (let i = 0; i < MAX_FITTED_LOOKS + 1; i += 1) looks = addFittedLook(looks, fitted({ itemId: `g${i}` }))
    expect(looks).toHaveLength(MAX_FITTED_LOOKS)
    expect(addFittedLook(looks, fitted({ itemId: ' ' }))).toEqual(looks)
    expect(addFittedLook(looks, fitted({ size: '' }))).toEqual(looks)
  })

  it('ranks a clean suggested-size fit ahead of warned, drifting fits', () => {
    const cleanFit = fitted()
    const warned = fitted({ itemId: 'g2', warnings: ['Tight at the shoulders'], suggestedSize: 'L' })
    const drifting = fitted({ itemId: 'g3', easeCmBust: 22 })
    expect(bestFittedLook([warned, drifting, cleanFit])?.itemId).toBe('g1')
    expect(rankFittedLooks([warned, cleanFit]).map(l => l.itemId)).toEqual(['g1', 'g2'])
    expect(fittedLookScore(cleanFit)).toBeLessThan(fittedLookScore(warned))
  })

  it('removes one size of a garment without touching the other', () => {
    const looks = [fitted(), fitted({ size: 'L' })]
    expect(removeFittedLook(looks, 'g1', 'M').map(l => l.size)).toEqual(['L'])
    expect(removeFittedLook(looks, 'g1')).toEqual([])
  })
})
