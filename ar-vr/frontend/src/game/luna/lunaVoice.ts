/**
 * Luna's spoken voice (Pack 2 F2.6 / Pack 8 F8.5).
 *
 * Text stays primary: the speech bubble always shows what Luna says, and
 * voice is an opt-in extra spoken with the browser's own device voices
 * (Web Speech API). Nothing is recorded or uploaded — synthesis happens
 * locally with voices already on the player's device. The player picks the
 * voice, pitch, rate and volume in Settings; every choice persists
 * device-locally and can be turned off at any time.
 */

export interface LunaVoiceSettings {
  enabled: boolean
  /** SpeechSynthesisVoice.voiceURI, or '' for the platform default. */
  voiceURI: string
  pitch: number // 0.5 .. 1.5
  rate: number // 0.7 .. 1.3
  volume: number // 0 .. 1
}

export const DEFAULT_LUNA_VOICE: LunaVoiceSettings = {
  enabled: false,
  voiceURI: '',
  pitch: 1.1,
  rate: 1,
  volume: 0.9,
}

const STORAGE_KEY = 'ory-luna-voice-settings'

const clampNum = (value: unknown, min: number, max: number, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : fallback
}

/** Normalise arbitrary persisted data into safe voice settings. */
export function sanitiseLunaVoice(value: unknown): LunaVoiceSettings {
  const raw = (value ?? {}) as Partial<LunaVoiceSettings>
  return {
    enabled: raw.enabled === true,
    voiceURI: typeof raw.voiceURI === 'string' ? raw.voiceURI : '',
    pitch: clampNum(raw.pitch, 0.5, 1.5, DEFAULT_LUNA_VOICE.pitch),
    rate: clampNum(raw.rate, 0.7, 1.3, DEFAULT_LUNA_VOICE.rate),
    volume: clampNum(raw.volume, 0, 1, DEFAULT_LUNA_VOICE.volume),
  }
}

export function loadLunaVoiceSettings(): LunaVoiceSettings {
  try {
    const raw = globalThis.localStorage?.getItem(STORAGE_KEY)
    return raw ? sanitiseLunaVoice(JSON.parse(raw)) : { ...DEFAULT_LUNA_VOICE }
  } catch {
    return { ...DEFAULT_LUNA_VOICE }
  }
}

export function saveLunaVoiceSettings(settings: LunaVoiceSettings): void {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(sanitiseLunaVoice(settings)))
  } catch {
    /* storage unavailable: the setting applies this session */
  }
}

/** True when the browser can speak at all (Web Speech synthesis present). */
export function lunaVoiceSupported(): boolean {
  return typeof globalThis !== 'undefined' && 'speechSynthesis' in globalThis
}

/** Voices installed on this device (may be empty until voiceschanged fires). */
export function listLunaVoices(): SpeechSynthesisVoice[] {
  if (!lunaVoiceSupported()) return []
  try {
    return globalThis.speechSynthesis.getVoices()
  } catch {
    return []
  }
}

/** Strip chat decoration so Luna speaks words, not punctuation theatre. */
export function sanitiseSpeechText(text: string): string {
  return text
    .replace(/[“”"]/g, '')
    .replace(/[*_~`>#]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 240)
}

/**
 * Speak `text` in Luna's voice. Returns false (and says nothing) when voice
 * is off, unsupported, or the text is empty. Any already-playing line is
 * cancelled first so lines never queue up behind each other.
 */
export function speakLuna(text: string, settings: LunaVoiceSettings): boolean {
  const clean = sanitiseSpeechText(text)
  if (!clean || !settings.enabled || !lunaVoiceSupported()) return false
  try {
    const synth = globalThis.speechSynthesis
    const utterance = new SpeechSynthesisUtterance(clean)
    const voices = synth.getVoices()
    const chosen = settings.voiceURI
      ? voices.find(voice => voice.voiceURI === settings.voiceURI)
      : undefined
    if (chosen) utterance.voice = chosen
    const safe = sanitiseLunaVoice(settings)
    utterance.pitch = safe.pitch
    utterance.rate = safe.rate
    utterance.volume = safe.volume
    synth.cancel()
    synth.speak(utterance)
    return true
  } catch {
    return false
  }
}

/** Stop any in-flight line (e.g. the player just turned voice off). */
export function stopLunaVoice(): void {
  if (!lunaVoiceSupported()) return
  try {
    globalThis.speechSynthesis.cancel()
  } catch {
    /* nothing was playing */
  }
}
