import { describe, expect, it } from 'vitest'
import { accumulateMetres } from './DailyGoals'

describe('accumulateMetres', () => {
  it('carries fractional steps across 60fps frames until a whole metre lands', () => {
    let acc = 0
    let whole = 0
    for (let frame = 0; frame < 20; frame++) {
      const next = accumulateMetres(acc, 0.07)
      acc = next.accumulator
      whole += next.whole
    }
    expect(whole).toBe(1)
    expect(acc).toBeCloseTo(0.4, 6)
  })

  it('emits multiple metres for a fast (sprint/drive) frame and never goes negative', () => {
    expect(accumulateMetres(0.5, 2.6)).toEqual({ whole: 3, accumulator: expect.closeTo(0.1, 6) })
    expect(accumulateMetres(0, -3)).toEqual({ whole: 0, accumulator: 0 })
    expect(accumulateMetres(-1, 0.5)).toEqual({ whole: 0, accumulator: 0.5 })
  })
})
