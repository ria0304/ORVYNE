/**
 * Whole-world performance budget.
 *
 * The venue reports measure a single scene; this module evaluates a *sustained*
 * session across the loaded city (home, district, mall, 24 destinations, NPCs,
 * pets and streaming). It consumes the same FrameStats the renderer already
 * publishes and turns a sequence of samples into a summary plus budget
 * violations, so the same rules apply to a local run, CI and a future
 * multi-client harness.
 *
 * Nothing here invents numbers: metrics that are unavailable stay null and are
 * skipped rather than counted as a pass.
 */

export interface WorldPerfSample {
  /** Milliseconds since the sample sequence started. */
  atMs: number
  fps: number
  averageFrameMs: number
  p95FrameMs: number
  drawCalls: number
  heapBytes: number | null
}

export interface WorldPerformanceBudget {
  /** Lowest acceptable instantaneous FPS across the session. */
  minFps: number
  /** Highest acceptable p95 frame time in milliseconds. */
  maxP95FrameMs: number
  /** Highest acceptable draw calls in a single sample. */
  maxDrawCalls: number
  /** Highest acceptable absolute JS heap in bytes (null samples are skipped). */
  maxHeapBytes: number
  /** Highest acceptable heap growth in bytes between the first and last sample. */
  maxHeapGrowthBytes: number
}

export const DEFAULT_WORLD_BUDGET: WorldPerformanceBudget = {
  minFps: 30,
  maxP95FrameMs: 33,
  maxDrawCalls: 1200,
  maxHeapBytes: 768 * 1024 * 1024,
  maxHeapGrowthBytes: 96 * 1024 * 1024,
}

export interface WorldPerformanceSummary {
  samples: number
  durationMs: number
  minFps: number
  meanFps: number
  maxP95FrameMs: number
  maxDrawCalls: number
  heapStartBytes: number | null
  heapEndBytes: number | null
  heapGrowthBytes: number | null
}

export interface WorldPerformanceViolation {
  metric: 'minFps' | 'maxP95FrameMs' | 'maxDrawCalls' | 'maxHeapBytes' | 'maxHeapGrowthBytes'
  actual: number
  limit: number
}

export interface WorldPerformanceEvaluation {
  ok: boolean
  summary: WorldPerformanceSummary
  violations: WorldPerformanceViolation[]
}

const finite = (value: number | null | undefined): value is number =>
  typeof value === 'number' && Number.isFinite(value)

/** Aggregate a session of samples. Returns null when there is nothing to measure. */
export function summariseWorldPerformance(
  samples: readonly WorldPerfSample[],
): WorldPerformanceSummary | null {
  const valid = samples.filter(sample =>
    finite(sample.fps) && finite(sample.p95FrameMs) && finite(sample.drawCalls))
  if (!valid.length) return null
  const ordered = [...valid].sort((a, b) => a.atMs - b.atMs)
  const heaps = ordered.map(sample => sample.heapBytes).filter(finite)
  const fpsTotal = ordered.reduce((sum, sample) => sum + sample.fps, 0)
  return {
    samples: ordered.length,
    durationMs: Math.max(0, ordered[ordered.length - 1].atMs - ordered[0].atMs),
    minFps: Math.min(...ordered.map(sample => sample.fps)),
    meanFps: Math.round((fpsTotal / ordered.length) * 10) / 10,
    maxP95FrameMs: Math.max(...ordered.map(sample => sample.p95FrameMs)),
    maxDrawCalls: Math.max(...ordered.map(sample => sample.drawCalls)),
    heapStartBytes: heaps.length ? heaps[0] : null,
    heapEndBytes: heaps.length ? heaps[heaps.length - 1] : null,
    heapGrowthBytes: heaps.length ? heaps[heaps.length - 1] - heaps[0] : null,
  }
}

/** Compare a summary against a budget. Unavailable metrics never produce a violation. */
export function evaluateWorldPerformance(
  summary: WorldPerformanceSummary,
  budget: WorldPerformanceBudget = DEFAULT_WORLD_BUDGET,
): WorldPerformanceEvaluation {
  const violations: WorldPerformanceViolation[] = []
  const check = (metric: WorldPerformanceViolation['metric'], actual: number | null, limit: number, lowerIsBetter = false) => {
    if (!finite(actual)) return
    if (lowerIsBetter ? actual < limit : actual > limit) violations.push({ metric, actual, limit })
  }
  check('minFps', summary.minFps, budget.minFps, true)
  check('maxP95FrameMs', summary.maxP95FrameMs, budget.maxP95FrameMs)
  check('maxDrawCalls', summary.maxDrawCalls, budget.maxDrawCalls)
  check('maxHeapBytes', summary.heapEndBytes, budget.maxHeapBytes)
  check('maxHeapGrowthBytes', summary.heapGrowthBytes, budget.maxHeapGrowthBytes)
  return { ok: violations.length === 0, summary, violations }
}

/** One-line machine-readable summary for test logs and report capture. */
export function formatWorldPerformance(evaluation: WorldPerformanceEvaluation): string {
  const { summary, violations } = evaluation
  const heapMb = summary.heapGrowthBytes === null ? 'n/a' : `${Math.round(summary.heapGrowthBytes / (1024 * 1024))} MB`
  const verdict = violations.length === 0 ? 'PASS' : `FAIL (${violations.map(v => v.metric).join(', ')})`
  return `${verdict} · ${summary.samples} samples / ${Math.round(summary.durationMs / 1000)} s · min ${summary.minFps} fps · mean ${summary.meanFps} fps · p95 ${summary.maxP95FrameMs} ms · ${summary.maxDrawCalls} draws · heap growth ${heapMb}`
}
