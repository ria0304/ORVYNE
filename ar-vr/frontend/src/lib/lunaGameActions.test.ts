import { describe, expect, it } from 'vitest'
import { colourForPaint, matchByName, parseLunaGameAction, slotForCategory } from './lunaGameActions'

describe('Luna game actions', () => {
  it('parses explicit wear, buy, place and paint commands', () => {
    expect(parseLunaGameAction('wear the burgundy dress')).toMatchObject({ kind: 'wear', query: 'burgundy dress' })
    expect(parseLunaGameAction('buy two gold rings')).toMatchObject({ kind: 'buy', query: 'gold rings', qty: 2 })
    expect(parseLunaGameAction('place a lamp in the bedroom')).toMatchObject({
      kind: 'place', furnitureKind: 'lamp', room: 'bedroom',
    })
    expect(parseLunaGameAction('paint the walls sage')).toMatchObject({ kind: 'paint', query: 'sage' })
    expect(parseLunaGameAction('make my home warm')).toMatchObject({ kind: 'lighting', query: 'warm' })
  })

  it('does not turn questions into world mutations', () => {
    expect(parseLunaGameAction('what should I wear tonight?')).toBeNull()
    expect(parseLunaGameAction('where can I buy a gift?')).toBeNull()
    expect(parseLunaGameAction('take me to the café')).toBeNull()
  })

  it('resolves paint colours and catalogue matches', () => {
    expect(colourForPaint('a warm burgundy')).toBe('#8d3f3a')
    expect(colourForPaint('#123456')).toBe('#123456')
    expect(colourForPaint('not-a-colour')).toBeNull()
    expect(matchByName([
      { name: 'Gold signet ring', category: 'ring', color: 'gold' },
      { name: 'Silver chain', category: 'necklace', color: 'silver' },
    ], 'gold ring')?.name).toBe('Gold signet ring')
    expect(slotForCategory('outerwear')).toBe('outer')
    expect(slotForCategory('jewellery')).toBeNull()
  })
})
