import { describe, expect, it } from 'vitest'
import { accentFor, PALETTE, PALETTE_HEX } from './palette'

describe('palette tokens (F2.1)', () => {
  // Values below are copied from styles/tokens.css (--ory-* tokens).
  // If a token changes there, update PALETTE_HEX and this list together.
  it('mirrors the CSS tokens in styles/tokens.css', () => {
    expect(PALETTE_HEX).toMatchObject({
      obsidian: '#0a0b10',
      charcoal: '#11131a',
      gold: '#d8b98a',
      goldBright: '#f0d9b5',
      ivory: '#f4efe7',
      wya: '#7fbfa8',
      tryon: '#e0a86a',
      velaris: '#b49ae0',
      luna: '#e08aa8',
    })
  })

  it('numeric forms match the hex forms', () => {
    for (const [key, hex] of Object.entries(PALETTE_HEX)) {
      expect(PALETTE[key as keyof typeof PALETTE_HEX]).toBe(Number.parseInt(hex.slice(1), 16))
    }
  })

  it('accentFor maps each domain service and defaults to gold', () => {
    expect(accentFor('wardrobe')).toBe(PALETTE.wya)
    expect(accentFor('fitting')).toBe(PALETTE.tryon)
    expect(accentFor('jewellery')).toBe(PALETTE.velaris)
    expect(accentFor('luna')).toBe(PALETTE.luna)
    expect(accentFor('mystery')).toBe(PALETTE.gold)
  })
})
