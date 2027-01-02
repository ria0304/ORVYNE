import { describe, expect, it } from 'vitest'
import { harmonyPercent, hueOf, itemMatchesPalette, paletteMatchPercent, wheelPoints } from './smartMirrorMath'
import type { LookItem } from '../state/types'

const item = (color: string, name = 'piece'): LookItem =>
  ({ slot: 'top', category: 'top', item_id: name, name, color })

describe('smart mirror math (F5.2)', () => {
  it('maps hues and puts greys last', () => {
    expect(hueOf('#ff0000')).toBeCloseTo(0)
    expect(hueOf('#00ff00')).toBeCloseTo(120)
    expect(hueOf('#0000ff')).toBeCloseTo(240)
    expect(hueOf('#808080')).toBe(999)
    expect(hueOf('not-a-colour')).toBe(999)
  })

  it('places points on the unit circle by hue', () => {
    const points = wheelPoints([item('#ff0000'), item('#0000ff')])
    expect(points).toHaveLength(2)
    for (const p of points) expect(Math.hypot(p.x, p.y)).toBeCloseTo(1)
    expect(points[0].y).toBeCloseTo(-1)
  })

  it('harmony percent mirrors the backend family tiers', () => {
    expect(harmonyPercent([item('#111111'), item('#222222')])).toBe(92)
    expect(harmonyPercent([item('#111111'), item('#222222'), item('#333333')])).toBe(74)
    expect(harmonyPercent([])).toBe(92)
  })

  it('palette match counts near-palette colours only (R2 D1 season tint)', () => {
    // Autumn palette entry #A9522F (rust): exact + near matches count, icy blue does not.
    expect(itemMatchesPalette('#A9522F', ['#A9522F'])).toBe(true)
    expect(itemMatchesPalette('#B45A36', ['#A9522F'])).toBe(true)
    expect(itemMatchesPalette('#A7C4E2', ['#A9522F'])).toBe(false)
    expect(itemMatchesPalette('#A9522F', [])).toBe(false)
    expect(itemMatchesPalette(undefined, ['#A9522F'])).toBe(false)
    const autumn = ['#A9522F', '#C9A24A', '#6B7048']
    expect(paletteMatchPercent([item('#A9522F'), item('#C9A24A'), item('#A7C4E2')], autumn)).toBe(67)
    expect(paletteMatchPercent([], autumn)).toBe(0)
    expect(paletteMatchPercent([item('#A9522F')], [])).toBe(0)
  })
})
