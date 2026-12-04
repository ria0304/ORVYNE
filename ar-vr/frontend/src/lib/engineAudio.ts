import { engineTone } from './drive'

/** Procedural engine loop (no audio files). Start on a user gesture; safe to call where Web Audio is missing. */
export interface EngineAudio {
  update(speed: number, throttle: boolean): void
  stop(): void
}

export function createEngineAudio(muted = false): EngineAudio {
  const Ctor = typeof window === 'undefined'
    ? undefined
    : window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor || muted) return { update() {}, stop() {} }
  let ctx: AudioContext
  try { ctx = new Ctor() } catch { return { update() {}, stop() {} } }
  const master = ctx.createGain()
  master.gain.value = 0
  const filter = ctx.createBiquadFilter()
  filter.type = 'lowpass'
  filter.frequency.value = 600
  const saw = ctx.createOscillator()
  saw.type = 'sawtooth'
  const sub = ctx.createOscillator()
  sub.type = 'square'
  const subGain = ctx.createGain()
  subGain.gain.value = 0.4
  saw.connect(filter)
  sub.connect(subGain).connect(filter)
  filter.connect(master).connect(ctx.destination)
  saw.start()
  sub.start()
  if (ctx.state === 'suspended') void ctx.resume().catch(() => undefined)
  let stopped = false
  return {
    update(speed, throttle) {
      if (stopped) return
      const { frequency, gain } = engineTone(speed, throttle)
      const now = ctx.currentTime
      saw.frequency.setTargetAtTime(frequency, now, 0.06)
      sub.frequency.setTargetAtTime(frequency / 2, now, 0.06)
      filter.frequency.setTargetAtTime(380 + frequency * 9, now, 0.08)
      master.gain.setTargetAtTime(gain, now, 0.05)
    },
    stop() {
      if (stopped) return
      stopped = true
      try {
        master.gain.setTargetAtTime(0, ctx.currentTime, 0.04)
        window.setTimeout(() => { try { saw.stop(); sub.stop(); void ctx.close() } catch { /* already closed */ } }, 250)
      } catch { /* ignore */ }
    },
  }
}
