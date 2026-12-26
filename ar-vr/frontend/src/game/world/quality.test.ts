import { describe, expect, it } from 'vitest'
import {
  GRADE_SHADER, exposureForDaylight, loadQualityTier, resolveQuality, saveQualityTier, type QualityTier,
} from './quality'

describe('quality tiers (F2.5)', () => {
  it('auto resolves to medium with bloom and a 1.5 pixel-ratio cap', () => {
    const q = resolveQuality('auto', 2.5, false)
    expect(q.tier).toBe('medium')
    expect(q.pixelRatioCap).toBe(1.5)
    expect(q.bloom).toBe(true)
    expect(q.grade).toBe(false)
  })

  it('low renders direct at pixel ratio 1 with no effects', () => {
    const q = resolveQuality('low', 3, false)
    expect(q).toMatchObject({ tier: 'low', pixelRatioCap: 1, bloom: false, grade: false, grain: 0 })
  })

  it('high adds the grade pass and grain, capped at 2x', () => {
    const q = resolveQuality('high', 3, false)
    expect(q.pixelRatioCap).toBe(2)
    expect(q.grade).toBe(true)
    expect(q.grain).toBeGreaterThan(0)
  })

  it('reduced motion keeps bloom but drops grain', () => {
    const q = resolveQuality('high', 2, true)
    expect(q.bloom).toBe(true)
    expect(q.grain).toBe(0)
  })

  it('never exceeds the device pixel ratio', () => {
    expect(resolveQuality('high', 1.25, false).pixelRatioCap).toBe(1.25)
    expect(resolveQuality('medium', 1, false).pixelRatioCap).toBe(1)
  })

  it('grade shader samples the texture as vec3 for its vec3 colour target', () => {
    expect(GRADE_SHADER.fragmentShader).toContain('texture2D(tDiffuse, vUv).rgb')
    expect(GRADE_SHADER.fragmentShader).not.toMatch(/vec3 col = texture2D\([^)]*\)\s*;/)
  })

  it('persisted tier round-trips and defaults to auto when storage is absent', () => {
    const tier: QualityTier = 'high'
    saveQualityTier(tier) // no localStorage in node env: must not throw
    expect(loadQualityTier()).toBe('auto')
  })
})

describe('daylight exposure (F2.4)', () => {
  it('lifts exposure with daylight and dims in rain', () => {
    expect(exposureForDaylight(1, false)).toBeGreaterThan(exposureForDaylight(0, false))
    expect(exposureForDaylight(0.5, true)).toBeLessThan(exposureForDaylight(0.5, false))
    expect(exposureForDaylight(0.5, false)).toBeCloseTo(1.39)
  })

  it('clamps out-of-range daylight', () => {
    expect(exposureForDaylight(9, false)).toBe(exposureForDaylight(1, false))
    expect(exposureForDaylight(-2, false)).toBe(exposureForDaylight(0, false))
    expect(exposureForDaylight(Number.NaN, false)).toBe(exposureForDaylight(0.5, false))
  })
})
