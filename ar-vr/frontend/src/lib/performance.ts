/**
 * Renderer instrumentation for the venue and editor scenes.
 *
 * Samples real frame deltas from the animation loop and exposes FPS, average
 * and p95 frame time, plus optional renderer counters (draw calls, triangles,
 * geometries, textures) and the browser heap estimate where available.
 * Nothing here invents numbers: unavailable metrics stay null.
 */

export interface RendererCounters {
  drawCalls?: number
  triangles?: number
  geometries?: number
  textures?: number
  programs?: number
}

export interface FrameStats {
  samples: number
  fps: number
  averageFrameMs: number
  p95FrameMs: number
  maxFrameMs: number
  heapBytes: number | null
  counters: RendererCounters | null
}

export const DEFAULT_WINDOW = 90

export function percentile(values: readonly number[], ratio: number): number {
  if (!values.length) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const clamped = Math.min(1, Math.max(0, ratio))
  // Nearest-rank percentile: p95 of a small sample is the largest sample,
  // not an interpolation that understates tail latency.
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(clamped * sorted.length) - 1))
  return sorted[index]
}

export function summariseFrames(
  frameMs: readonly number[],
  heapBytes: number | null = null,
  counters: RendererCounters | null = null,
): FrameStats {
  const valid = frameMs.filter(value => Number.isFinite(value) && value > 0)
  if (!valid.length) {
    return { samples: 0, fps: 0, averageFrameMs: 0, p95FrameMs: 0, maxFrameMs: 0, heapBytes, counters }
  }
  const total = valid.reduce((sum, value) => sum + value, 0)
  const average = total / valid.length
  return {
    samples: valid.length,
    fps: average > 0 ? Math.round((1000 / average) * 10) / 10 : 0,
    averageFrameMs: Math.round(average * 100) / 100,
    p95FrameMs: Math.round(percentile(valid, 0.95) * 100) / 100,
    maxFrameMs: Math.round(Math.max(...valid) * 100) / 100,
    heapBytes,
    counters,
  }
}

export function formatStats(stats: FrameStats): string {
  const memory = stats.heapBytes === null ? 'n/a' : `${Math.round(stats.heapBytes / (1024 * 1024))} MB`
  const draws = stats.counters?.drawCalls ?? 'n/a'
  return `${stats.fps} fps · avg ${stats.averageFrameMs} ms · p95 ${stats.p95FrameMs} ms · ${draws} draws · heap ${memory}`
}

/** Sliding-window sampler intended to be fed from one render loop. */
export class PerformanceMonitor {
  private frames: number[] = []
  private latestCounters: RendererCounters | null = null
  private latestHeap: number | null = null

  constructor(private readonly windowSize = DEFAULT_WINDOW) {}

  frame(deltaMs: number, counters?: RendererCounters): void {
    if (!Number.isFinite(deltaMs) || deltaMs <= 0) return
    this.frames.push(deltaMs)
    if (this.frames.length > this.windowSize) this.frames.shift()
    if (counters) this.latestCounters = { ...counters }
    const memory = (globalThis.performance as Performance & { memory?: { usedJSHeapSize: number } })?.memory
    this.latestHeap = memory ? memory.usedJSHeapSize : null
  }

  stats(): FrameStats {
    return summariseFrames(this.frames, this.latestHeap, this.latestCounters)
  }

  reset(): void {
    this.frames = []
    this.latestCounters = null
    this.latestHeap = null
  }
}

/** Read renderer.info without coupling this module to Three.js. */
export function countersFromInfo(info: {
  render?: { calls?: number; triangles?: number }
  memory?: { geometries?: number; textures?: number }
  programs?: unknown[] | null
} | null | undefined): RendererCounters | null {
  if (!info) return null
  return {
    drawCalls: info.render?.calls ?? 0,
    triangles: info.render?.triangles ?? 0,
    geometries: info.memory?.geometries ?? 0,
    textures: info.memory?.textures ?? 0,
    programs: Array.isArray(info.programs) ? info.programs.length : 0,
  }
}
