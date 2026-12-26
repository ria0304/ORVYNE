/** Lightweight Web Audio synth chimes (no external audio files required). */

let sharedCtx: AudioContext | null = null

function audioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor) return null
  if (!sharedCtx) sharedCtx = new Ctor()
  return sharedCtx
}

export type ChimeKind = 'mission' | 'levelup' | 'interact'

export interface Vec3Like { x: number; y: number; z: number }

export interface ListenerPose {
  position: Vec3Like
  /** Radians around Y; 0 looks down -Z (matching the player/camera yaw). */
  yaw: number
}

export interface SpatialOptions {
  /** Distance at (and inside) which a source is at full volume, metres. */
  refDistance?: number
  /** Distance beyond which a source is silent, metres. */
  maxDistance?: number
}

const clamp01 = (value: number): number => Math.max(0, Math.min(1, value))
const clampPan = (value: number): number => Math.max(-1, Math.min(1, value))

/**
 * Stereo pan (-1 left, +1 right) of a source relative to the listener's
 * facing. Horizontal only: stereo cannot convey front/back, but lateral and
 * distance cues are enough for interaction feedback to feel located.
 */
export function spatialPan(listener: ListenerPose, source: Vec3Like): number {
  const dx = source.x - listener.position.x
  const dz = source.z - listener.position.z
  const length = Math.hypot(dx, dz)
  if (length === 0) return 0
  const cos = Math.cos(listener.yaw)
  const sin = Math.sin(listener.yaw)
  // Right vector for yaw 0 (= looking down -Z) is +X: (cos yaw, -sin yaw).
  return clampPan((dx * cos - dz * sin) / length)
}

/** Inverse-distance attenuation, fading fully out at `maxDistance`. */
export function distanceAttenuation(distance: number, options: SpatialOptions = {}): number {
  const refDistance = Math.max(0.01, options.refDistance ?? 2)
  const maxDistance = Math.max(refDistance, options.maxDistance ?? 40)
  if (!Number.isFinite(distance) || distance <= 0) return 1
  if (distance >= maxDistance) return 0
  const inverse = inverseAttenuation(refDistance, distance)
  const fade = 1 - distance / maxDistance
  return clamp01(inverse * fade)
}

const inverseAttenuation = (refDistance: number, distance: number): number =>
  refDistance / Math.max(distance, refDistance)

/** Combined gain for a source heard by a listener. */
export function spatialGain(
  baseVolume: number,
  listener: ListenerPose,
  source: Vec3Like,
  options: SpatialOptions = {},
): number {
  const distance = Math.hypot(
    source.x - listener.position.x,
    source.y - listener.position.y,
    source.z - listener.position.z,
  )
  return clamp01(baseVolume) * distanceAttenuation(distance, options)
}

/** Six-tenths of a second of triangle chime, panned by `pan` and scaled by `gain`. */
export function playSpatialChime(
  kind: ChimeKind,
  pan: number,
  gainValue: number,
  muted = false,
): void {
  if (muted || gainValue <= 0) return
  const ctx = audioContext()
  if (!ctx) return
  const notes = kind === 'mission'
    ? [523.25, 659.25, 783.99, 1046.5]
    : kind === 'levelup'
      ? [440, 554.37, 659.25]
      : [587.33, 783.99]
  const now = ctx.currentTime
  const peak = Math.max(0, Math.min(0.12, 0.06 * gainValue))
  if (peak <= 0) return
  notes.forEach((freq, idx) => {
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    const panner = typeof ctx.createStereoPanner === 'function' ? ctx.createStereoPanner() : null
    osc.type = 'triangle'
    osc.frequency.setValueAtTime(freq, now + idx * 0.08)
    gain.gain.setValueAtTime(peak, now + idx * 0.08)
    gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.08 + 0.25)
    osc.connect(gain)
    if (panner) {
      panner.pan.value = clampPan(pan)
      gain.connect(panner)
      panner.connect(ctx.destination)
    } else {
      gain.connect(ctx.destination)
    }
    osc.start(now + idx * 0.08)
    osc.stop(now + idx * 0.08 + 0.26)
  })
}

export function playChime(kind: ChimeKind, muted = false, volume = 1): void {
  if (muted || volume <= 0) return
  const ctx = audioContext()
  if (!ctx) return
  try {
    if (ctx.state === 'suspended') void ctx.resume()
    const notes = kind === 'mission'
      ? [523.25, 659.25, 783.99, 1046.5]
      : kind === 'levelup'
        ? [440, 554.37, 659.25]
        : [587.33, 783.99]
    const now = ctx.currentTime
    const gainValue = Math.max(0, Math.min(0.12, 0.06 * volume))
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'triangle'
      osc.frequency.setValueAtTime(freq, now + idx * 0.08)
      gain.gain.setValueAtTime(gainValue, now + idx * 0.08)
      gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.08 + 0.25)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + idx * 0.08)
      osc.stop(now + idx * 0.08 + 0.26)
    })
  } catch {
    /* ignore audio errors in headless/restricted browsers */
  }
}
