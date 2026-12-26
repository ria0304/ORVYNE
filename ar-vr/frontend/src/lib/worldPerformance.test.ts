import { describe, expect, it } from 'vitest'
import {
  DEFAULT_SESSION_TREND_OPTIONS,
  DEFAULT_WORLD_BUDGET,
  analyseWorldSessionTrend,
  evaluateWorldPerformance,
  formatWorldPerformance,
  formatWorldSessionTrend,
  summariseWorldPerformance,
  type WorldPerfSample,
} from './worldPerformance'

const sample = (atMs: number, overrides: Partial<WorldPerfSample> = {}): WorldPerfSample => ({
  atMs,
  fps: 60,
  averageFrameMs: 16.67,
  p95FrameMs: 17,
  drawCalls: 400,
  heapBytes: 64 * 1024 * 1024,
  avatarDrawCalls: 0,
  textureMemoryBytes: null,
  ...overrides,
})

describe('summariseWorldPerformance', () => {
  it('returns null for an empty or invalid session', () => {
    expect(summariseWorldPerformance([])).toBeNull()
    expect(summariseWorldPerformance([sample(0, { fps: Number.NaN })])).toBeNull()
  })

  it('reports extrema, mean and heap growth', () => {
    const summary = summariseWorldPerformance([
      sample(0, { fps: 60, p95FrameMs: 16, drawCalls: 380, heapBytes: 50 * 1024 * 1024 }),
      sample(1000, { fps: 45, p95FrameMs: 22, drawCalls: 420, heapBytes: 54 * 1024 * 1024 }),
      sample(2000, { fps: 30, p95FrameMs: 30, drawCalls: 500, heapBytes: 58 * 1024 * 1024 }),
    ])
    expect(summary).not.toBeNull()
    expect(summary!.samples).toBe(3)
    expect(summary!.durationMs).toBe(2000)
    expect(summary!.minFps).toBe(30)
    expect(summary!.meanFps).toBe(45)
    expect(summary!.maxP95FrameMs).toBe(30)
    expect(summary!.maxDrawCalls).toBe(500)
    expect(summary!.heapGrowthBytes).toBe(8 * 1024 * 1024)
  })

  it('sorts by timestamp and skips missing heap values', () => {
    const summary = summariseWorldPerformance([
      sample(2000, { heapBytes: null }),
      sample(0, { heapBytes: 40 * 1024 * 1024 }),
    ])
    expect(summary!.durationMs).toBe(2000)
    expect(summary!.heapStartBytes).toBe(40 * 1024 * 1024)
    expect(summary!.heapEndBytes).toBe(40 * 1024 * 1024)
    expect(summary!.heapGrowthBytes).toBe(0)
  })
})

describe('evaluateWorldPerformance', () => {
  const healthy = summariseWorldPerformance([sample(0), sample(1000)])!

  it('passes a session inside the budget', () => {
    const result = evaluateWorldPerformance(healthy)
    expect(result.ok).toBe(true)
    expect(result.violations).toEqual([])
  })

  it('reports each metric that exceeds its limit', () => {
    const summary = summariseWorldPerformance([
      sample(0, { fps: 12, p95FrameMs: 90, drawCalls: 4000, heapBytes: 100 * 1024 * 1024 }),
      sample(1000, { fps: 60, p95FrameMs: 17, drawCalls: 400, heapBytes: 900 * 1024 * 1024 }),
    ])!
    const result = evaluateWorldPerformance(summary)
    expect(result.ok).toBe(false)
    const metrics = result.violations.map(violation => violation.metric)
    expect(metrics).toContain('minFps')
    expect(metrics).toContain('maxP95FrameMs')
    expect(metrics).toContain('maxDrawCalls')
    expect(metrics).toContain('maxHeapBytes')
    expect(metrics).toContain('maxHeapGrowthBytes')
  })

  it('does not fail metrics that are unavailable', () => {
    const summary = summariseWorldPerformance([sample(0, { heapBytes: null })])!
    const result = evaluateWorldPerformance(summary)
    expect(result.violations.some(violation => violation.metric === 'maxHeapBytes')).toBe(false)
    expect(result.violations.some(violation => violation.metric === 'maxHeapGrowthBytes')).toBe(false)
  })

  it('honours a custom budget and formats a verdict line', () => {
    const evaluation = evaluateWorldPerformance(healthy, { ...DEFAULT_WORLD_BUDGET, minFps: 90 })
    expect(evaluation.ok).toBe(false)
    expect(formatWorldPerformance(evaluation)).toContain('FAIL (minFps)')
    expect(formatWorldPerformance(evaluateWorldPerformance(healthy))).toContain('PASS')
  })
})

const session = (fpsAt: (index: number) => number, heapAt: (index: number) => number | null, count = 12): WorldPerfSample[] =>
  Array.from({ length: count }, (_, index) => sample(index * 1000, { fps: fpsAt(index), heapBytes: heapAt(index) }))

describe('analyseWorldSessionTrend', () => {
  it('declares a short session insufficient', () => {
    const trend = analyseWorldSessionTrend([sample(0), sample(1000)], DEFAULT_SESSION_TREND_OPTIONS)
    expect(trend.verdict).toBe('insufficient')
    expect(trend.firstHalfMeanFps).toBeNull()
    expect(trend.heapSlopeBytesPerMinute).toBeNull()
  })

  it('reports a steady session as stable with a flat heap', () => {
    const trend = analyseWorldSessionTrend(session(() => 58, () => 64 * 1024 * 1024))
    expect(trend.verdict).toBe('stable')
    expect(trend.fpsDriftPct).toBe(0)
    expect(trend.drawCallDriftPct).toBe(0)
    expect(trend.heapSlopeBytesPerMinute).toBe(0)
    expect(trend.leakSuspected).toBe(false)
    expect(formatWorldSessionTrend(trend)).toContain('STABLE')
  })

  it('flags a frame rate that drifts down in the second half', () => {
    const trend = analyseWorldSessionTrend(session(index => (index < 6 ? 60 : 30), () => null))
    expect(trend.verdict).toBe('degrading')
    expect(trend.fpsDriftPct).toBeLessThan(0)
    expect(trend.firstHalfMeanFps).toBe(60)
    expect(trend.secondHalfMeanFps).toBe(30)
    expect(trend.heapSlopeBytesPerMinute).toBeNull()
    expect(formatWorldSessionTrend(trend)).toContain('DEGRADING')
  })

  it('flags draw calls that creep upward even when the frame rate holds', () => {
    const samples = Array.from({ length: 12 }, (_, index) =>
      sample(index * 1000, { drawCalls: index < 6 ? 400 : 700 }))
    const trend = analyseWorldSessionTrend(samples)
    expect(trend.verdict).toBe('degrading')
    expect(trend.drawCallDriftPct).toBeGreaterThan(DEFAULT_SESSION_TREND_OPTIONS.maxDrawCallDriftPct)
  })

  it('suspects a leak from a rising heap slope', () => {
    const mb = 1024 * 1024
    // 100 MB gained over 11 seconds ≈ 545 MB/min, far above the limit.
    const trend = analyseWorldSessionTrend(session(() => 58, index => 64 * mb + index * 10 * mb))
    expect(trend.leakSuspected).toBe(true)
    expect(trend.verdict).toBe('degrading')
    expect(trend.heapSlopeBytesPerMinute! > DEFAULT_SESSION_TREND_OPTIONS.maxHeapBytesPerMinute).toBe(true)
    expect(formatWorldSessionTrend(trend)).toContain('leak suspected')
  })

  it('accepts a custom option set and ignores non-finite heap samples', () => {
    const samples = session(() => 58, index => (index % 2 === 0 ? 64 * 1024 * 1024 : null))
    const trend = analyseWorldSessionTrend(samples, { ...DEFAULT_SESSION_TREND_OPTIONS, minSamples: 12, maxFpsDriftPct: 0 })
    expect(trend.verdict).toBe('stable')
    expect(trend.heapSlopeBytesPerMinute).toBe(0)
  })
})
