import { describe, expect, it } from 'vitest'
import { backdropVisible, facadeVisible, lodFor, lodRanges, shouldAnimate, wantsDetail } from './lod'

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

  it('streams facades only within the reduced range (R2 A2 spawn budget)', () => {
    expect(facadeVisible(40, 'medium')).toBe(true)
    expect(facadeVisible(41, 'medium')).toBe(false)
    expect(facadeVisible(26, 'low')).toBe(true)
    expect(facadeVisible(27, 'low')).toBe(false)
    expect(facadeVisible(55, 'high')).toBe(true)
    expect(facadeVisible(56, 'high')).toBe(false)
    expect(facadeVisible(Number.NaN, 'medium')).toBe(false)
    // Spawn (0,9) to the far North-Avenue sites is ~66 m: culled on medium.
    expect(facadeVisible(66, 'medium')).toBe(false)
    expect(facadeVisible(21, 'medium')).toBe(true)
  })

  it('streams backdrops tighter than facades (R2 A2)', () => {
    expect(backdropVisible(35, 'medium')).toBe(true)
    expect(backdropVisible(36, 'medium')).toBe(false)
    expect(facadeVisible(36, 'medium')).toBe(true)
    expect(backdropVisible(Number.NaN, 'low')).toBe(false)
  })

  it('separates animation from cosmetic detail', () => {
    expect(shouldAnimate(15, 'medium')).toBe(true)
    expect(wantsDetail(15, 'medium')).toBe(true)
    expect(shouldAnimate(30, 'medium')).toBe(true)
    expect(wantsDetail(30, 'medium')).toBe(false)
  })
})
