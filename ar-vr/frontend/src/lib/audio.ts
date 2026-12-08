/** Lightweight Web Audio synth chimes (no external audio files required). */

let sharedCtx: AudioContext | null = null

function audioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor) return null
  if (!sharedCtx) sharedCtx = new Ctor()
  return sharedCtx
}

export function playChime(kind: 'mission' | 'levelup' | 'interact', muted = false, volume = 1): void {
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
