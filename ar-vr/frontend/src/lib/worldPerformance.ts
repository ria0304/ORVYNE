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
  /** Number of draw calls attributed to avatars/NPCs. */
  avatarDrawCalls: number
  /** Texture memory in bytes. */
  textureMemoryBytes: number | null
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
  /** Average draw calls attributed to avatars/NPCs across the session. */
  avgAvatarDrawCalls: number
  /** Peak texture memory across the session (null when unavailable). */
  maxTextureMemoryBytes: number | null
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
  const avatarDrawCallsTotal = ordered.reduce((sum, sample) => sum + sample.avatarDrawCalls, 0)
  const textureMemories = ordered.map(sample => sample.textureMemoryBytes).filter(finite)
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
    /** Average avatar draw calls across the session. */
    avgAvatarDrawCalls: ordered.length ? Math.round((avatarDrawCallsTotal / ordered.length) * 10) / 10 : 0,
    /** Peak texture memory across the session. */
    maxTextureMemoryBytes: textureMemories.length ? Math.max(...textureMemories) : null,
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
  /** avgAvatarDrawCalls is always a number, no violation check needed */
  return { ok: violations.length === 0, summary, violations }
}

/** One-line machine-readable summary for test logs and report capture. */
export function formatWorldPerformance(evaluation: WorldPerformanceEvaluation): string {
  const { summary, violations } = evaluation
  const heapMb = summary.heapGrowthBytes === null ? 'n/a' : `${Math.round(summary.heapGrowthBytes / (1024 * 1024))} MB`
  const verdict = violations.length === 0 ? 'PASS' : `FAIL (${violations.map(v => v.metric).join(', ')})`
  return `${verdict} · ${summary.samples} samples / ${Math.round(summary.durationMs / 1000)} s · min ${summary.minFps} fps · mean ${summary.meanFps} fps · p95 ${summary.maxP95FrameMs} ms · ${summary.maxDrawCalls} draws · avg avatar ${summary.avgAvatarDrawCalls} draws · heap growth ${heapMb}`
}

/**
 * Long-session trends. A budget pass on the whole session can still hide a
 * gradual slide (frame rate drifting down, draw calls creeping up, the heap
 * climbing without bound). This compares the two halves of a session and fits
 * a heap slope so slow degradation is reported instead of averaged away.
 */
export interface WorldSessionTrendOptions {
  /** Below this many valid samples the session is too short to judge. */
  minSamples: number
  /** Allowed drop from the first-half to the second-half mean FPS, in percent. */
  maxFpsDriftPct: number
  /** Allowed upward draw-call drift between halves, in percent. */
  maxDrawCallDriftPct: number
  /** Heap slope above which growth is treated as a possible leak, bytes/minute. */
  maxHeapBytesPerMinute: number
}

export const DEFAULT_SESSION_TREND_OPTIONS: WorldSessionTrendOptions = {
  minSamples: 8,
  maxFpsDriftPct: 25,
  maxDrawCallDriftPct: 20,
  maxHeapBytesPerMinute: 12 * 1024 * 1024,
}

export type WorldSessionVerdict = 'stable' | 'degrading' | 'insufficient'

export interface WorldSessionTrend {
  samples: number
  durationMs: number
  firstHalfMeanFps: number | null
  secondHalfMeanFps: number | null
  /** (second − first) / first × 100. Negative means the frame rate fell. */
  fpsDriftPct: number | null
  drawCallDriftPct: number | null
  /** Least-squares heap growth in bytes per minute (null when < 2 heap samples). */
  heapSlopeBytesPerMinute: number | null
  leakSuspected: boolean
  verdict: WorldSessionVerdict
}

const mean = (values: readonly number[]): number =>
  values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0

const driftPct = (first: number, second: number): number | null =>
  first > 0 ? ((second - first) / first) * 100 : null

/** Least-squares slope of heap bytes against elapsed minutes. */
function heapSlopePerMinute(points: ReadonlyArray<{ atMs: number; bytes: number }>): number | null {
  if (points.length < 2) return null
  const xs = points.map(point => point.atMs / 60000)
  const ys = points.map(point => point.bytes)
  const xMean = mean(xs)
  const yMean = mean(ys)
  let numerator = 0
  let denominator = 0
  for (let i = 0; i < xs.length; i += 1) {
    numerator += (xs[i] - xMean) * (ys[i] - yMean)
    denominator += (xs[i] - xMean) ** 2
  }
  if (denominator === 0) return null
  return numerator / denominator
}

export function analyseWorldSessionTrend(
  samples: readonly WorldPerfSample[],
  options: WorldSessionTrendOptions = DEFAULT_SESSION_TREND_OPTIONS,
): WorldSessionTrend {
  const valid = samples.filter(sample =>
    finite(sample.fps) && finite(sample.p95FrameMs) && finite(sample.drawCalls))
  const ordered = [...valid].sort((a, b) => a.atMs - b.atMs)
  const durationMs = ordered.length
    ? Math.max(0, ordered[ordered.length - 1].atMs - ordered[0].atMs)
    : 0

  if (ordered.length < Math.max(2, options.minSamples)) {
    return {
      samples: ordered.length,
      durationMs,
      firstHalfMeanFps: null,
      secondHalfMeanFps: null,
      fpsDriftPct: null,
      drawCallDriftPct: null,
      heapSlopeBytesPerMinute: null,
      leakSuspected: false,
      verdict: 'insufficient',
    }
  }

  const split = Math.floor(ordered.length / 2)
  const first = ordered.slice(0, split)
  const second = ordered.slice(split)
  const firstHalfMeanFps = mean(first.map(sample => sample.fps))
  const secondHalfMeanFps = mean(second.map(sample => sample.fps))
  const fpsDrift = driftPct(firstHalfMeanFps, secondHalfMeanFps)
  const drawCallDrift = driftPct(
    mean(first.map(sample => sample.drawCalls)),
    mean(second.map(sample => sample.drawCalls)),
  )
  const heapPoints = ordered
    .filter((sample): sample is WorldPerfSample & { heapBytes: number } => finite(sample.heapBytes))
    .map(sample => ({ atMs: sample.atMs, bytes: sample.heapBytes }))
  const heapSlope = heapSlopePerMinute(heapPoints)
  const leakSuspected = heapSlope !== null && heapSlope > options.maxHeapBytesPerMinute

  const degrading =
    (fpsDrift !== null && -fpsDrift > options.maxFpsDriftPct) ||
    (drawCallDrift !== null && drawCallDrift > options.maxDrawCallDriftPct) ||
    leakSuspected

  return {
    samples: ordered.length,
    durationMs,
    firstHalfMeanFps: Math.round(firstHalfMeanFps * 10) / 10,
    secondHalfMeanFps: Math.round(secondHalfMeanFps * 10) / 10,
    fpsDriftPct: fpsDrift === null ? null : Math.round(fpsDrift * 10) / 10,
    drawCallDriftPct: drawCallDrift === null ? null : Math.round(drawCallDrift * 10) / 10,
    heapSlopeBytesPerMinute: heapSlope === null ? null : Math.round(heapSlope),
    leakSuspected,
    verdict: degrading ? 'degrading' : 'stable',
  }
}

/** One-line trend summary for long-session logs and report capture. */
export function formatWorldSessionTrend(trend: WorldSessionTrend): string {
  const drift = trend.fpsDriftPct === null ? 'n/a' : `${trend.fpsDriftPct > 0 ? '+' : ''}${trend.fpsDriftPct}%`
  const heap = trend.heapSlopeBytesPerMinute === null
    ? 'n/a'
    : `${(trend.heapSlopeBytesPerMinute / (1024 * 1024)).toFixed(2)} MB/min`
  return `${trend.verdict.toUpperCase()} · ${trend.samples} samples / ${Math.round(trend.durationMs / 1000)} s · fps drift ${drift} · draws drift ${trend.drawCallDriftPct === null ? 'n/a' : `${trend.drawCallDriftPct}%`} · heap slope ${heap}${trend.leakSuspected ? ' (leak suspected)' : ''}`
}
