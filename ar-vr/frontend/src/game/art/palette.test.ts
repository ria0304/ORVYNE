import { describe, expect, it } from 'vitest'
import tokensCss from '../../styles/tokens.css?raw'
import { accentFor, PALETTE, PALETTE_HEX } from './palette'

describe('palette tokens (F2.1)', () => {
  it('mirrors the CSS tokens in styles/tokens.css', () => {
    const css = tokensCss
    const token = (name: string) => css.match(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`))?.[1]
    expect(token('--ory-obsidian')).toBe(PALETTE_HEX.obsidian)
    expect(token('--ory-charcoal')).toBe(PALETTE_HEX.charcoal)
    expect(token('--ory-gold')).toBe(PALETTE_HEX.gold)
    expect(token('--ory-gold-bright')).toBe(PALETTE_HEX.goldBright)
    expect(token('--ory-ivory')).toBe(PALETTE_HEX.ivory)
    expect(token('--ory-wya')).toBe(PALETTE_HEX.wya)
    expect(token('--ory-tryon')).toBe(PALETTE_HEX.tryon)
    expect(token('--ory-velaris')).toBe(PALETTE_HEX.velaris)
    expect(token('--ory-luna')).toBe(PALETTE_HEX.luna)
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
