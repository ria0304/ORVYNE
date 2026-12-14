/**
 * Game settings (Pack 11, F11.2): device-local preferences persisted under
 * one versioned key. Quality tier itself lives in world/quality.ts
 * (`ory-quality-tier`); this module owns the rest — resolution cap, base
 * FOV, look sensitivity, subtitles, text scale, interact key remap and
 * southpaw gamepad layout. Sanitisation is total: corrupt storage can
 * never produce NaN or out-of-range values.
 */

export interface GameSettings {
  /** Pixel-ratio cap ceiling: 1 | 1.5 | 2 (2 = follow quality tier cap). */
  resolutionScale: number
  /** Base vertical FOV at rest (speed widening adds on top). */
  baseFov: number
  /** Look sensitivity multiplier for mouse/gamepad look. */
  sensitivity: number
  /** Show Luna/NPC speech as subtitle text (always available in the bubble). */
  subtitles: boolean
  /** UI text scale percent (90..130). */
  textScale: number
  /** Primary interact key (lowercase KeyboardEvent.key). */
  interactKey: string
  /** Southpaw gamepad layout: move with the right stick, look with the left. */
  southpaw: boolean
  /** Colour-vision simulation applied to the 3D canvas. */
  colourBlind: 'none' | 'protan' | 'deutan' | 'tritan'
  /** Dyslexia-friendly type stack + letter spacing. */
  dyslexiaFont: boolean
  /** One-handed layout: touch controls gathered to the right thumb. */
  oneHanded: boolean
  /** High-contrast surfaces/text. */
  highContrast: boolean
  /** Icon Mode (NG+): set-completing chapter pays double after the finale. */
  iconMode: boolean
}

export const DEFAULT_GAME_SETTINGS: GameSettings = {
  resolutionScale: 2,
  baseFov: 58,
  sensitivity: 1,
  subtitles: true,
  textScale: 100,
  interactKey: 'e',
  southpaw: false,
  colourBlind: 'none',
  dyslexiaFont: false,
  oneHanded: false,
  highContrast: false,
  iconMode: false,
}

const KEY = 'ory-game-settings-v1'
const clampNum = (value: unknown, min: number, max: number, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : fallback
}

export function sanitiseGameSettings(value: unknown): GameSettings {
  const raw = (value ?? {}) as Partial<GameSettings>
  const res = clampNum(raw.resolutionScale, 1, 2, DEFAULT_GAME_SETTINGS.resolutionScale)
  const interactKey = typeof raw.interactKey === 'string' && /^[a-z]$/.test(raw.interactKey.toLowerCase())
    ? raw.interactKey.toLowerCase()
    : DEFAULT_GAME_SETTINGS.interactKey
  return {
    resolutionScale: res === 1.25 ? 1.25 : res,
    baseFov: clampNum(raw.baseFov, 50, 75, DEFAULT_GAME_SETTINGS.baseFov),
    sensitivity: clampNum(raw.sensitivity, 0.4, 2.2, DEFAULT_GAME_SETTINGS.sensitivity),
    subtitles: raw.subtitles !== false,
    textScale: clampNum(raw.textScale, 90, 130, DEFAULT_GAME_SETTINGS.textScale),
    interactKey,
    southpaw: raw.southpaw === true,
    colourBlind: raw.colourBlind === 'protan' || raw.colourBlind === 'deutan' || raw.colourBlind === 'tritan'
      ? raw.colourBlind : 'none',
    dyslexiaFont: raw.dyslexiaFont === true,
    oneHanded: raw.oneHanded === true,
    highContrast: raw.highContrast === true,
    iconMode: raw.iconMode === true,
  }
}

export function loadGameSettings(): GameSettings {
  try {
    const raw = globalThis.localStorage?.getItem(KEY)
    return raw ? sanitiseGameSettings(JSON.parse(raw)) : { ...DEFAULT_GAME_SETTINGS }
  } catch {
    return { ...DEFAULT_GAME_SETTINGS }
  }
}

export function saveGameSettings(settings: GameSettings): void {
  try {
    globalThis.localStorage?.setItem(KEY, JSON.stringify(sanitiseGameSettings(settings)))
  } catch {
    /* storage unavailable: settings apply this session */
  }
}

/** Local player-position save (Pack 11 resume): versioned, validated on read. */
export interface ResumeSave {
  version: 1
  x: number
  z: number
  yaw: number
  missionId: string | null
  savedAt: number
}

const SAVE_KEY = 'ory-save-v1'

export function writeResumeSave(save: Omit<ResumeSave, 'version' | 'savedAt'>): void {
  try {
    if (!Number.isFinite(save.x) || !Number.isFinite(save.z) || !Number.isFinite(save.yaw)) return
    const payload: ResumeSave = {
      version: 1,
      x: save.x, z: save.z, yaw: save.yaw,
      missionId: save.missionId ?? null,
      savedAt: Date.now(),
    }
    globalThis.localStorage?.setItem(SAVE_KEY, JSON.stringify(payload))
  } catch {
    /* storage unavailable: resume is best-effort */
  }
}

export function readResumeSave(): ResumeSave | null {
  try {
    const raw = globalThis.localStorage?.getItem(SAVE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<ResumeSave>
    if (parsed.version !== 1) return null
    if (!Number.isFinite(parsed.x) || !Number.isFinite(parsed.z) || !Number.isFinite(parsed.yaw)) return null
    return {
      version: 1,
      x: parsed.x as number, z: parsed.z as number, yaw: parsed.yaw as number,
      missionId: typeof parsed.missionId === 'string' ? parsed.missionId : null,
      savedAt: typeof parsed.savedAt === 'number' ? parsed.savedAt : 0,
    }
  } catch {
    return null
  }
}
