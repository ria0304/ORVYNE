import { describe, expect, it } from 'vitest'
import { countersFromInfo, formatStats, PerformanceMonitor, percentile, summariseFrames } from './performance'

describe('performance statistics', () => {
  it('computes fps, average, p95 and max from real frame deltas', () => {
    const stats = summariseFrames([10, 20, 10, 20, 100], 2048, { drawCalls: 12 })
    expect(stats.samples).toBe(5)
    expect(stats.fps).toBe(31.3)
    expect(stats.averageFrameMs).toBe(32)
    expect(stats.p95FrameMs).toBe(100)
    expect(stats.maxFrameMs).toBe(100)
    expect(stats.heapBytes).toBe(2048)
    expect(stats.counters?.drawCalls).toBe(12)
  })

  it('ignores invalid samples and reports an empty window honestly', () => {
    expect(summariseFrames([]).fps).toBe(0)
    expect(summariseFrames([0, -1, Number.NaN, Number.POSITIVE_INFINITY]).samples).toBe(0)
  })

  it('keeps only the sliding window', () => {
    const monitor = new PerformanceMonitor(3)
    for (const value of [10, 10, 10, 40]) monitor.frame(value)
    const stats = monitor.stats()
    expect(stats.samples).toBe(3)
    expect(stats.averageFrameMs).toBe(20)
  })

  it('formats a human-readable line without inventing missing metrics', () => {
    const line = formatStats(summariseFrames([16.67], null, null))
    expect(line).toContain('60 fps')
    expect(line).toContain('heap n/a')
  })

  it('maps renderer.info counters', () => {
    const counters = countersFromInfo({ render: { calls: 4, triangles: 900 }, memory: { geometries: 2, textures: 3 }, programs: [1, 2] })
    expect(counters).toEqual({ drawCalls: 4, triangles: 900, geometries: 2, textures: 3, programs: 2 })
    expect(countersFromInfo(null)).toBeNull()
  })
})

describe('percentile', () => {
  it('clamps the ratio and handles empty input', () => {
    expect(percentile([1, 2, 3, 4], 0.5)).toBe(2)
    expect(percentile([1, 2, 3, 4], 2)).toBe(4)
    expect(percentile([], 0.5)).toBe(0)
  })
})
