import { describe, expect, it } from 'vitest'
import { lodFor, lodRanges, shouldAnimate, wantsDetail } from './lod'

describe('world LOD budgets', () => {
  it('keeps nearer actors at higher detail and culls the far field', () => {
    expect(lodFor(0, 'medium')).toBe('full')
    expect(lodFor(15, 'medium')).toBe('full')
    expect(lodFor(30, 'medium')).toBe('reduced')
    expect(lodFor(60, 'medium')).toBe('culled')
  })

  it('shrinks ranges on weaker devices', () => {
    expect(lodRanges('low').reduced).toBeLessThan(lodRanges('medium').reduced)
    expect(lodRanges('medium').reduced).toBeLessThan(lodRanges('high').reduced)
    expect(lodFor(30, 'low')).toBe('culled')
    expect(lodFor(45, 'high')).toBe('reduced')
    expect(lodFor(45, 'medium')).toBe('culled')
  })

  it('treats invalid distances as culled rather than animating unknowns', () => {
    expect(lodFor(Number.NaN, 'high')).toBe('culled')
    expect(lodFor(-3, 'high')).toBe('culled')
    expect(shouldAnimate(Number.POSITIVE_INFINITY, 'high')).toBe(false)
  })

  it('separates animation from cosmetic detail', () => {
    expect(shouldAnimate(15, 'medium')).toBe(true)
    expect(wantsDetail(15, 'medium')).toBe(true)
    expect(shouldAnimate(30, 'medium')).toBe(true)
    expect(wantsDetail(30, 'medium')).toBe(false)
  })
})
