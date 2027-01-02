import { describe, expect, it } from 'vitest'
import { MAX_PATRONAGE_CREDITS, npcBusinessSubtitle, parsePatronageAmount } from './npcBusiness'

describe('NPC business helpers', () => {
  it('bounds patronage like the gateway', () => {
    expect(parsePatronageAmount('1')).toBe(1)
    expect(parsePatronageAmount(String(MAX_PATRONAGE_CREDITS))).toBe(MAX_PATRONAGE_CREDITS)
    expect(parsePatronageAmount('0')).toBeNull()
    expect(parsePatronageAmount('501')).toBeNull()
    expect(parsePatronageAmount('gift')).toBeNull()
    expect(parsePatronageAmount('12.9')).toBe(12)
  })

  it('summarises a business without overstating reputation', () => {
    expect(npcBusinessSubtitle({ npc_name: 'Juno', kind: 'boutique', reputation: 0.62, stock: 4 }))
      .toBe('Juno · boutique · reputation 62% · 4 in stock')
    expect(npcBusinessSubtitle({ reputation: 3, stock: -2 }))
      .toBe('Neighbour · shop · reputation 100% · 0 in stock')
  })
})
