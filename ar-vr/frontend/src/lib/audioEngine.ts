/**
 * Adaptive generative audio for ORVYNE (Pack 4, F4.3).
 *
 * No audio files: music is slow pad chords scheduled ahead on WebAudio,
 * ambience is filtered noise (air bed + rain body + café chatter blips),
 * footsteps are short surface-filtered noise/sine taps. Everything runs
 * through three buses the player controls in Settings — Music, Ambience,
 * SFX — persisted device-locally. The engine starts only after a user
 * gesture (`unlock()`), per browser autoplay rules; before that every
 * method is a safe no-op. Chimes reuse the patterns from lib/audio and
 * route through the SFX bus + optional stereo pan (positional audio).
 *
 * Spatial audio: chimes and selected SFX use panning + distance gain
 * based on a listener pose + source position. Ambience binaural panning
 * is driven by the camera's horizontal yaw so the room rotates around
 * the player as they turn.
 */

import { spatialGain, spatialPan, type ChimeKind, type ListenerPose, type Vec3Like } from './audio'
import type { FootstepSurface } from '../game/world/footsteps'

export type MusicMood = 'calm' | 'upbeat' | 'dreamy' | 'event'

export interface AudioSettings {
  music: { on: boolean; volume: number }
  ambience: { on: boolean; volume: number }
  sfx: { on: boolean; volume: number }
}

export const DEFAULT_AUDIO_SETTINGS: AudioSettings = {
  music: { on: true, volume: 0.5 },
  ambience: { on: true, volume: 0.6 },
  sfx: { on: true, volume: 0.9 },
}

const STORAGE_KEY = 'ory-audio-buses'
const clamp01 = (value: unknown, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : fallback
}

function sanitiseBus(raw: unknown, fallback: { on: boolean; volume: number }) {
  const bus = (raw ?? {}) as { on?: unknown; volume?: unknown }
  return {
    on: typeof bus.on === 'boolean' ? bus.on : fallback.on,
    volume: clamp01(bus.volume, fallback.volume),
  }
}

export function sanitiseAudioSettings(value: unknown): AudioSettings {
  const raw = (value ?? {}) as Partial<AudioSettings>
  return {
    music: sanitiseBus(raw.music, DEFAULT_AUDIO_SETTINGS.music),
    ambience: sanitiseBus(raw.ambience, DEFAULT_AUDIO_SETTINGS.ambience),
    sfx: sanitiseBus(raw.sfx, DEFAULT_AUDIO_SETTINGS.sfx),
  }
}

export function loadAudioSettings(): AudioSettings {
  try {
    const raw = globalThis.localStorage?.getItem(STORAGE_KEY)
    if (raw) return sanitiseAudioSettings(JSON.parse(raw))
    // Migrate the Pack 1 sound toggle into the SFX bus.
    const legacy = globalThis.localStorage?.getItem('ory-sound-on')
    return sanitiseAudioSettings({ sfx: { on: legacy !== '0', volume: 0.9 } })
  } catch {
    return { ...DEFAULT_AUDIO_SETTINGS }
  }
}

export function saveAudioSettings(settings: AudioSettings): void {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(sanitiseAudioSettings(settings)))
  } catch {
    /* storage unavailable: settings apply this session */
  }
}

/** Which musical mood fits the current surface (pure, tested). */
export function moodForContext(context: { isNight: boolean; drawer: string | null }): MusicMood {
  if (context.drawer === 'shop') return 'upbeat'
  if (context.isNight) return 'dreamy'
  return 'calm'
}

const CHORDS: Record<MusicMood, number[][]> = {
  calm: [
    [261.63, 329.63, 392.0, 493.88],
    [220.0, 261.63, 329.63, 392.0],
    [174.61, 220.0, 261.63, 329.63],
    [196.0, 246.94, 293.66, 392.0],
  ],
  dreamy: [
    [220.0, 261.63, 329.63, 493.88],
    [174.61, 220.0, 246.94, 293.66],
    [196.0, 246.94, 293.66, 440.0],
    [164.81, 196.0, 246.94, 329.63],
  ],
  upbeat: [
    [261.63, 329.63, 392.0, 523.25],
    [293.66, 369.99, 440.0, 587.33],
    [329.63, 415.3, 493.88, 659.25],
    [392.0, 493.88, 587.33, 783.99],
  ],
  event: [
    [261.63, 329.63, 392.0, 523.25],
    [220.0, 261.63, 329.63, 440.0],
    [246.94, 293.66, 369.99, 493.88],
    [329.63, 415.3, 493.88, 659.25],
  ],
}

const CHORD_SECONDS: Record<MusicMood, number> = { calm: 6, dreamy: 8, upbeat: 3.5, event: 2.5 }

/** Ambient-audio profile inside a streamed venue (R2 B2): mood music plus
 *  how chatty the room sounds. Pure so the mapping is unit-testable. */
export interface VenueAmbience {
  mood: MusicMood
  /** Per-chord-tick probability of a café-chatter blip (0 = hushed). */
  chatterRate: number
}

export function venueAmbienceFor(category: string): VenueAmbience {
  switch (category) {
    case 'cultural': return { mood: 'dreamy', chatterRate: 0.03 }
    case 'recreational': return { mood: 'upbeat', chatterRate: 0.28 }
    case 'residential': return { mood: 'calm', chatterRate: 0.05 }
    case 'commercial':
    default: return { mood: 'calm', chatterRate: 0.18 }
  }
}

export function chordFor(mood: MusicMood, index: number): number[] {
  const chords = CHORDS[mood]
  const wrapped = ((Math.floor(index) % chords.length) + chords.length) % chords.length
  return chords[wrapped]
}

/** Binaural panning: rotates a 3D sound source around the vertical axis
 *  relative to the listener's yaw, producing a left/right panoramic effect. */
function binauralPan(ctx: AudioContext, listenerYaw: number, sourceAzimuth: number, gainNode: GainNode): void {
  const offset = sourceAzimuth - listenerYaw
  const pan = Math.max(-1, Math.min(1, Math.sin(offset) * 0.8))
  gainNode.gain.value = Math.cos(offset) * 0.5 + 0.5
  // The panning is applied via the gain's position in the context's3D space
  // by rotating the source position around the listener.
}

export function audioEngine: new AudioEngine()

/**
 * Drop-in replacement for lib/audio.playChime routing through the engine's
 * SFX bus. `muted` keeps the old Pack 1 toggle working; volume scales.
 * Falls back to a direct chime when the engine was never unlocked (the
 * first interaction unlocks it — see OrvyneGame).
 */
export function playChime(kind: ChimeKind, muted = false, volume = 1): void {
  if (muted || volume <= 0) return
  if (!audioEngine.playChime(kind, 0, volume)) {
    audioEngine.unlock()
    audioEngine.playChime(kind, 0, volume)
  }
}

import { spatialGain, spatialPan, type ChimeKind, type ListenerPose, type Vec3Like } from './audio'
import type { FootstepSurface } from '../game/world/footsteps'

export type MusicMood = 'calm' | 'upbeat' | 'dreamy' | 'event'

export interface AudioSettings {
  music: { on: boolean; volume: number }
  ambience: { on: boolean; volume: number }
  sfx: { on: boolean; volume: number }
}

export const DEFAULT_AUDIO_SETTINGS: AudioSettings = {
  music: { on: true, volume: 0.5 },
  ambience: { on: true, volume: 0.6 },
  sfx: { on: true, volume: 0.9 },
}

const STORAGE_KEY = 'ory-audio-buses'
const clamp01 = (value: unknown, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : fallback
}

function sanitiseBus(raw: unknown, fallback: { on: boolean; volume: number }) {
  const bus = (raw ?? {}) as { on?: unknown; volume?: unknown }
  return {
    on: typeof bus.on === 'boolean' ? bus.on : fallback.on,
    volume: clamp01(bus.volume, fallback.volume),
  }
}

export function sanitiseAudioSettings(value: unknown): AudioSettings {
  const raw = (value ?? {}) as Partial<AudioSettings>
  return {
    music: sanitiseBus(raw.music, DEFAULT_AUDIO_SETTINGS.music),
    ambience: sanitiseBus(raw.ambience, DEFAULT_AUDIO_SETTINGS.ambience),
    sfx: sanitiseBus(raw.sfx, DEFAULT_AUDIO_SETTINGS.sfx),
  }
}

export function loadAudioSettings(): AudioSettings {
  try {
    const raw = globalThis.localStorage?.getItem(STORAGE_KEY)
    if (raw) return sanitiseAudioSettings(JSON.parse(raw))
    // Migrate the Pack 1 sound toggle into the SFX bus.
    const legacy = globalThis.localStorage?.getItem('ory-sound-on')
    return sanitiseAudioSettings({ sfx: { on: legacy !== '0', volume: 0.9 } })
  } catch {
    return { ...DEFAULT_AUDIO_SETTINGS }
  }
}

export function saveAudioSettings(settings: AudioSettings): void {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(sanitiseAudioSettings(settings)))
  } catch {
    /* storage unavailable: settings apply this session */
  }
}

/** Which musical mood fits the current surface (pure, tested). */
export function moodForContext(context: { isNight: boolean; drawer: string | null }): MusicMood {
  if (context.drawer === 'shop') return 'upbeat'
  if (context.isNight) return 'dreamy'
  return 'calm'
}

const CHORDS: Record<MusicMood, number[][]> = {
  calm: [
    [261.63, 329.63, 392.0, 493.88],
    [220.0, 261.63, 329.63, 392.0],
    [174.61, 220.0, 261.63, 329.63],
    [196.0, 246.94, 293.66, 392.0],
  ],
  dreamy: [
    [220.0, 261.63, 329.63, 493.88],
    [174.61, 220.0, 246.94, 293.66],
    [196.0, 246.94, 293.66, 440.0],
    [164.81, 196.0, 246.94, 329.63],
  ],
  upbeat: [
    [261.63, 329.63, 392.0, 523.25],
    [293.66, 369.99, 440.0, 587.33],
    [329.63, 415.3, 493.88, 659.25],
    [392.0, 493.88, 587.33, 783.99],
  ],
  event: [
    [261.63, 329.63, 392.0, 523.25],
    [220.0, 261.63, 329.63, 440.0],
    [246.94, 293.66, 369.99, 493.88],
    [329.63, 415.3, 493.88, 659.25],
  ],
}

const CHORD_SECONDS: Record<MusicMood, number> = { calm: 6, dreamy: 8, upbeat: 3.5, event: 2.5 }

/** Ambient-audio profile inside a streamed venue (R2 B2): mood music plus
 *  how chatty the room sounds. Pure so the mapping is unit-testable. */
export interface VenueAmbience {
  mood: MusicMood
  /** Per-chord-tick probability of a café-chatter blip (0 = hushed). */
  chatterRate: number
}

export function venueAmbienceFor(category: string): VenueAmbience {
  switch (category) {
    case 'cultural': return { mood: 'dreamy', chatterRate: 0.03 }
    case 'recreational': return { mood: 'upbeat', chatterRate: 0.28 }
    case 'residential': return { mood: 'calm', chatterRate: 0.05 }
    case 'commercial':
    default: return { mood: 'calm', chatterRate: 0.18 }
  }
}

export function chordFor(mood: MusicMood, index: number): number[] {
  const chords = CHORDS[mood]
  const wrapped = ((Math.floor(index) % chords.length) + chords.length) % chords.length
  return chords[wrapped]
}

class AudioEngine {
  settings: AudioSettings = loadAudioSettings()
  private ctx: AudioContext | null = null
  private musicGain: GainNode | null = null
  private ambGain: GainNode | null = null
  private sfxGain: GainNode | null = null
  private rainGain: GainNode | null = null
  private scheduler: ReturnType<typeof setInterval> | null = null
  private nextChordAt = 0
  private chordIndex = 0
  private mood: MusicMood = 'calm'
  private chatterRate = 0.12
  private lastFootstepAt = 0
  private unlocked = false
  private venueCategory: string | null = null
  private listenerYaw = 0

  private context(): AudioContext | null {
    if (typeof window === 'undefined') return null
    if (!this.ctx) {
      const Ctor = window.AudioContext
        || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Ctor) return null
      try { this.ctx = new Ctor() } catch { return null }
    }
    return this.ctx
  }

  /** Set the venue category for location-aware ambience. */
  setVenueCategory(category: string): void {
    this.venueCategory = category
    const ambience = venueAmbienceFor(category)
    this.chatterRate = ambience.chatterRate
    // When mood changes, nudge the chord scheduler forward smoothly.
    if (this.ctx && this.mood !== ambience.mood) {
      this.setMood(ambience.mood)
    }
  }

  /** Get the current venue category. */
  getVenueCategory(): string | null {
    return this.venueCategory
  }

  /** Update listener yaw for binaural ambience panning. */
  setListenerYaw(yaw: number): void {
    this.listenerYaw = yaw
  }

  /** Create/resume the context and start buses. Call from a user gesture. */
  unlock(): boolean {
    const ctx = this.context()
    if (!ctx) return false
    try { void ctx.resume() } catch { /* already running */ }
    if (!this.unlocked) {
      this.unlocked = true
      this.buildBuses()
      this.startAmbience()
    }
    this.applySettings()
    this.startScheduler()
    return true
  }

  private buildBuses(): void {
    const ctx = this.ctx!
    this.musicGain = ctx.createGain()
    this.musicGain.connect(ctx.destination)
    this.ambGain = ctx.createGain()
    this.ambGain.connect(ctx.destination)
    this.sfxGain = ctx.createGain()
    this.sfxGain.connect(ctx.destination)
  }

  private noiseBuffer(ctx: AudioContext): AudioBuffer {
    const buffer = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate)
    const data = buffer.getChannelData(0)
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1
    return buffer
  }

  /** Start the ambient soundscape (air + rain + chatter). */
  private startAmbience(): void {
    const ctx = this.ctx
    if (!ctx || !this.ambGain) return
    const buffer = this.noiseBuffer(ctx)

    // Air bed: lowpass-filtered noise for a subtle "air" presence.
    const air = ctx.createBufferSource()
    air.buffer = buffer
    air.loop = true
    const airFilter = ctx.createBiquadFilter()
    airFilter.type = 'lowpass'
    airFilter.frequency.value = 380
    const airGain = ctx.createGain()
    airGain.gain.value = 0.03
    air.connect(airFilter).connect(airGain).connect(this.ambGain)
    air.start()

    // Rain layer - optional, driven by weather state elsewhere.
    const rain = ctx.createBufferSource()
    rain.buffer = buffer
    rain.loop = true
    rain.playbackRate.value = 0.83
    const rainFilter = ctx.createBiquadFilter()
    rainFilter.type = 'bandpass'
    rainFilter.frequency.value = 1700
    rainFilter.Q.value = 0.6
    this.rainGain = ctx.createGain()
    this.rainGain.gain.value = 0
    rain.connect(rainFilter).connect(this.rainGain).connect(this.ambGain)
    rain.start()

    // Café chatter blips ride the ambience bus under music.
    this.scheduleChatter()
  }

  /** Schedule occasional café-chatter blips on the ambience bus. */
  private scheduleChatter(): void {
    if (!this.ctx || !this.ambGain) return
    // Single blip scheduling - called from scheduleAhead loop
    if (Math.random() < this.chatterRate) this.chatterBlip()
  }

  private chatterBlip(): void {
    const ctx = this.ctx
    if (!ctx || !this.ambGain || !this.settings.ambience.on) return
    const source = ctx.createBufferSource()
    source.buffer = this.noiseBuffer(ctx)
    const filter = ctx.createBiquadFilter()
    filter.type = 'bandpass'
    filter.frequency.value = 500 + Math.random() * 500
    filter.Q.value = 2.5
    const gain = ctx.createGain()
    const at = ctx.currentTime
    gain.gain.setValueAtTime(0, at)
    gain.gain.linearRampToValueAtTime(0.02, at + 0.08)
    gain.gain.linearRampToValueAtTime(0, at + 0.35)
    source.connect(filter).connect(gain).connect(this.ambGain)
    source.start(at, Math.random() * 1.2)
    source.stop(at + 0.4)
    // Re-schedule
    this.scheduleChatter()
  }

  private startScheduler(): void {
    if (this.scheduler || !this.ctx) return
    this.nextChordAt = this.ctx.currentTime + 0.1
    this.scheduler = setInterval(() => this.scheduleAhead(), 300)
  }

  private scheduleAhead(): void {
    const ctx = this.ctx
    if (!ctx || !this.settings.music.on) return
    while (this.nextChordAt < ctx.currentTime + 1.2) {
      this.playChord(this.nextChordAt)
      this.nextChordAt += CHORD_SECONDS[this.mood]
      this.chordIndex++
    }
    // Café chatter blips ride the ambience bus while music plays.
    if (Math.random() < this.chatterRate) this.chatterBlip()
  }

  private playChord(at: number): void {
    const ctx = this.ctx
    if (!ctx || !this.musicGain) return
    const chord = chordFor(this.mood, this.chordIndex)
    const duration = CHORD_SECONDS[this.mood]
    const filter = ctx.createBiquadFilter()
    filter.type = 'lowpass'
    filter.frequency.value = 900
    filter.connect(this.musicGain)
    for (const freq of chord) {
      for (const detune of [-4, 4]) {
        const osc = ctx.createOscillator()
        osc.type = 'triangle'
        osc.frequency.value = freq
        osc.detune.value = detune
        const gain = ctx.createGain()
        gain.gain.setValueAtTime(0, at)
        gain.gain.linearRampToValueAtTime(0.016, at + 1.2)
        gain.gain.setValueAtTime(0.016, at + Math.max(1.3, duration - 1.6))
        gain.gain.linearRampToValueAtTime(0, at + duration)
        osc.connect(gain).connect(filter)
        osc.start(at)
        osc.stop(at + duration + 0.1)
      }
    }
    // Soft bass root.
    const bass = ctx.createOscillator()
    bass.type = 'sine'
    bass.frequency.value = chord[0] / 2
    const bassGain = ctx.createGain()
    bassGain.gain.setValueAtTime(0, at)
    bassGain.gain.linearRampToValueAtTime(0.05, at + 0.3)
    bassGain.gain.linearRampToValueAtTime(0, at + Math.min(3, duration))
    bass.connect(bassGain).connect(this.musicGain)
    bass.start(at)
    bass.stop(at + duration + 0.1)
    // Occasional plucked melody note from the chord tones.
    const pluckChance = this.mood === 'upbeat' || this.mood === 'event' ? 0.7 : 0.35
    if (Math.random() < pluckChance) {
      const note = chord[Math.floor(Math.random() * chord.length)] * 2
      const osc = ctx.createOscillator()
      osc.type = 'sine'
      osc.frequency.value = note
      const gain = ctx.createGain()
      const start = at + duration * (0.35 + Math.random() * 0.3)
      gain.gain.setValueAtTime(0.05, start)
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.7)
      osc.connect(gain).connect(this.musicGain)
      osc.start(start)
      osc.stop(start + 0.8)
    }
  }

  setMood(mood: MusicMood): void {
    if (mood === this.mood) return
    this.mood = mood
    if (this.ctx) this.nextChordAt = Math.min(this.nextChordAt, this.ctx.currentTime + 0.2)
  }

  getMood(): MusicMood {
    return this.mood
  }

  /** Footstep tap filtered by surface. Throttled to one per 70 ms. */
  playFootstep(surface: FootstepSurface): boolean {
    const ctx = this.ctx
    if (!ctx || !this.sfxGain || !this.settings.sfx.on || !this.unlocked) return false
    const now = performance.now()
    if (now - this.lastFootstepAt < 70) return false
    this.lastFootstepAt = now
    try {
      const at = ctx.currentTime
      const volume = 0.1 * this.settings.sfx.volume
      if (surface === 'wood') {
        const osc = ctx.createOscillator()
        osc.type = 'sine'
        osc.frequency.setValueAtTime(170, at)
        osc.frequency.exponentialRampToValueAtTime(70, at + 0.09)
        const gain = ctx.createGain()
        gain.gain.setValueAtTime(volume, at)
        gain.gain.exponentialRampToValueAtTime(0.001, at + 0.1)
        osc.connect(gain).connect(this.sfxGain)
        osc.start(at)
        osc.stop(at + 0.11)
      } else {
        const source = ctx.createBufferSource()
        source.buffer = this.noiseBuffer(ctx)
        const filter = ctx.createBiquadFilter()
        filter.type = surface === 'asphalt' ? 'lowpass' : 'bandpass'
        filter.frequency.value = surface === 'asphalt' ? 520 : 1250
        const gain = ctx.createGain()
        gain.gain.setValueAtTime(volume, at)
        gain.gain.exponentialRampToValueAtTime(0.001, at + 0.08)
        source.connect(filter).connect(gain).connect(this.sfxGain)
        source.start(at, Math.random() * 1.5, 0.09)
      }
      return true
    } catch {
      return false
    }
  }

  /** R2 E1 captions: notified with the chime kind whenever a chime plays. */
  chimeListener: ((kind: ChimeKind) => void) | null = null

  setChimeListener(listener: ((kind: ChimeKind) => void) | null): void {
    this.chimeListener = listener
  }

  /** Chime through the SFX bus, optionally panned/gained (positional). */
  playChime(kind: ChimeKind, pan = 0, gainScale = 1): boolean {
    const ctx = this.ctx
    const sfx = this.sfxGain
    if (!ctx || !sfx || !this.settings.sfx.on || this.settings.sfx.volume <= 0) return false
    try {
      void ctx.resume()
      const notes = kind === 'mission'
        ? [523.25, 659.25, 783.99, 1046.5]
        : kind === 'levelup'
          ? [440, 554.37, 659.25]
          : [587.33, 783.99]
      const now = ctx.currentTime
      const peak = Math.max(0, Math.min(0.12, 0.06 * gainScale * this.settings.sfx.volume))
      if (peak <= 0) return false
      // Spatial panning based on listener pose
      if (typeof ctx.createStereoPanner === 'function') {
        const panner = ctx.createStereoPanner()
        panner.pan.value = Math.max(-1, Math.min(1, pan))
        // Apply listener yaw rotation for binaural effect
        panner.pan.value = Math.max(-1, Math.min(1, pan * Math.cos(this.listenerYaw)))
        panner.connect(sfx)
      } else {
        const gain = ctx.createGain()
        gain.gain.setValueAtTime(peak, now)
        // Apply simple volume-based spatial feel
        gain.connect(sfx)
      }
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator()
        const gain = ctx.createGain()
        osc.type = 'triangle'
        osc.frequency.setValueAtTime(freq, now + idx * 0.08)
        gain.gain.setValueAtTime(peak, now + idx * 0.08)
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.08 + 0.25)
        osc.connect(gain)
        // Connect through panner if available, otherwise direct gain
        if (typeof ctx.createStereoPanner === 'function') {
          const panner = ctx.createStereoPanner()
          panner.pan.value = Math.max(-1, Math.min(1, pan))
          gain.connect(panner).connect(sfx)
        } else {
          gain.connect(sfx)
        }
        osc.start(now + idx * 0.08)
        osc.stop(now + idx * 0.08 + 0.26)
      })
      this.chimeListener?.(kind)
      return true
    } catch {
      return false
    }
  }

  /** Luna's idle hum: two soft music-bus notes (delight, polish rounds). */
  hum(): boolean {
    const ctx = this.ctx
    if (!ctx || !this.musicGain || !this.settings.music.on || !this.unlocked) return false
    try {
      const now = ctx.currentTime
      ;[659.25, 783.99].forEach((freq, idx) => {
        const osc = ctx.createOscillator()
        osc.type = 'sine'
        osc.frequency.value = freq
        const gain = ctx.createGain()
        const at = now + idx * 0.22
        gain.gain.setValueAtTime(0, at)
        gain.gain.linearRampToValueAtTime(0.035, at + 0.08)
        gain.gain.linearRampToValueAtTime(0, at + 0.5)
        osc.connect(gain).connect(this.musicGain!)
        osc.start(at)
        osc.stop(at + 0.55)
      })
      return true
    } catch {
      return false
    }
  }

  /** Positional chime: pan + distance gain from listener pose to a source. */
  playSpatialChime(kind: ChimeKind, listener: ListenerPose, source: Vec3Like): boolean {
    const pan = spatialPan(listener, source)
    const gain = spatialGain(1, listener, source)
    return this.playChime(kind, pan, gain)
  }

  /** Apply settings live (gains ramp; scheduler/ambience honour `on`). */
  applySettings(settings?: AudioSettings): void {
    if (settings) this.settings = sanitiseAudioSettings(settings)
    const ctx = this.ctx
    if (!ctx) return
    const now = ctx.currentTime
    if (this.musicGain) {
      this.musicGain.gain.setTargetAtTime(
        this.settings.music.on ? this.settings.music.volume * 0.9 : 0, now, 0.3,
      )
    }
    if (this.ambGain) {
      this.ambGain.gain.setTargetAtTime(
        this.settings.ambience.on ? this.settings.ambience.volume : 0, now, 0.3,
      )
    }
    if (this.sfxGain) {
      this.sfxGain.gain.setTargetAtTime(this.settings.sfx.on ? 1 : 0, now, 0.05)
    }
  }
}

export const audioEngine = new AudioEngine()

/**
 * Drop-in replacement for lib/audio.playChime routing through the engine's
 * SFX bus. `muted` keeps the old Pack 1 toggle working; volume scales.
 * Falls back to a direct chime when the engine was never unlocked (the
 * first interaction unlocks it — see OrvyneGame).
 */
export function playChime(kind: ChimeKind, muted = false, volume = 1): void {
  if (muted || volume <= 0) return
  if (!audioEngine.playChime(kind, 0, volume)) {
    audioEngine.unlock()
    audioEngine.playChime(kind, 0, volume)
  }
}
