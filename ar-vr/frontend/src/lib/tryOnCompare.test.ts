import { describe, expect, it } from 'vitest'
import { MAX_COMPARE_LOOKS, addCompareLook, removeCompareLook, type CompareLook } from './tryOnCompare'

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
