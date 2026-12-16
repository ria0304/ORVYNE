/**
 * Low-end performance budgets (Agent 2 / A5).
 *
 * Hard budgets for the low quality tier on constrained devices. Samples come
 * from the renderer (fps via rAF deltas, draw calls + geometries/textures
 * from renderer.info, heap from performance.memory when available) — the
 * e2e harness prints numbers; this module only judges pass/fail.
 */
export interface PerfBudgets {
  minFps: number
  maxDrawCalls: number
  maxGeometries: number
  maxTextures: number
  maxHeapBytes: number
  maxTextureMemoryBytes: number
}

export const LOW_END_BUDGET: PerfBudgets = {
  minFps: 24,
  maxDrawCalls: 900,
  maxGeometries: 1400,
  maxTextures: 220,
  maxHeapBytes: 420 * 1024 * 1024,
  maxTextureMemoryBytes: 256 * 1024 * 1024,
}

export const CPU_THROTTLE_4X = 4
export const CPU_THROTTLE_6X = 6

export interface PerfSample {
  fps: number
  drawCalls: number
  geometries?: number
  textures?: number
  heapBytes?: number
  textureMemoryBytes?: number
}

export interface PerfVerdict {
  pass: boolean
  failures: string[]
}

export function evaluatePerf(sample: PerfSample, budgets: PerfBudgets = LOW_END_BUDGET): PerfVerdict {
  const failures: string[] = []
  if (!(sample.fps >= budgets.minFps)) failures.push(`fps ${sample.fps.toFixed(1)} < ${budgets.minFps}`)
  if (sample.drawCalls > budgets.maxDrawCalls) failures.push(`drawCalls ${sample.drawCalls} > ${budgets.maxDrawCalls}`)
  if (sample.geometries !== undefined && sample.geometries > budgets.maxGeometries) {
    failures.push(`geometries ${sample.geometries} > ${budgets.maxGeometries}`)
  }
  if (sample.textures !== undefined && sample.textures > budgets.maxTextures) {
    failures.push(`textures ${sample.textures} > ${budgets.maxTextures}`)
  }
  if (sample.heapBytes !== undefined && sample.heapBytes > budgets.maxHeapBytes) {
    failures.push(`heapBytes ${sample.heapBytes} > ${budgets.maxHeapBytes}`)
  }
  if (sample.textureMemoryBytes !== undefined && sample.textureMemoryBytes > budgets.maxTextureMemoryBytes) {
    failures.push(`textureMemoryBytes ${sample.textureMemoryBytes} > ${budgets.maxTextureMemoryBytes}`)
  }
  return { pass: failures.length === 0, failures }
}

/** Update-throttling table per tier: far NPC/traffic ticks are skipped on low. */
export function updateStride(tier: 'low' | 'medium' | 'high', frameIndex: number): { traffic: boolean; remote: boolean } {
  if (tier === 'low') return { traffic: frameIndex % 3 === 0, remote: frameIndex % 2 === 0 }
  if (tier === 'medium') return { traffic: frameIndex % 2 === 0, remote: true }
  return { traffic: true, remote: true }
}

/** rAF fps sampler helper used by the e2e harness (counts frames over a window). */
export function fpsFromFrameTimes(timesMs: readonly number[]): number {
  if (timesMs.length < 2) return 0
  const span = timesMs[timesMs.length - 1] - timesMs[0]
  if (span <= 0) return 0
  return ((timesMs.length - 1) / span) * 1000
}
