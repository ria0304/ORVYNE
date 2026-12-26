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
  /** Full keyboard remapping (R2 E1): lowercase KeyboardEvent.key values.
   *  Arrow keys always work as movement aliases on top of these. */
  bindForward: string
  bindBack: string
  bindLeft: string
  bindRight: string
  bindJump: string
  bindSprint: string
  bindCrouch: string
  bindPhoto: string
  bindFirstPerson: string
  bindAutopilot: string
  bindResetLook: string
  /** Captions for key sound events (chimes, weather changes). */
  captions: boolean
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
  /** Reduce camera bob / non-essential animation. */
  reduceMotion: boolean
  /** Disable lightning/strobe-like flashes. */
  reduceFlash: boolean
  /** Master audio mute (overrides per-bus on). */
  muteAudio: boolean
}

export const DEFAULT_GAME_SETTINGS: GameSettings = {
  resolutionScale: 2,
  baseFov: 58,
  sensitivity: 1,
  subtitles: true,
  textScale: 100,
  interactKey: 'e',
  bindForward: 'w',
  bindBack: 's',
  bindLeft: 'a',
  bindRight: 'd',
  bindJump: ' ',
  bindSprint: 'shift',
  bindCrouch: 'c',
  bindPhoto: 'p',
  bindFirstPerson: 'v',
  bindAutopilot: 't',
  bindResetLook: 'r',
  captions: true,
  southpaw: false,
  colourBlind: 'none',
  dyslexiaFont: false,
  oneHanded: false,
  highContrast: false,
  iconMode: false,
  reduceMotion: false,
  reduceFlash: false,
  muteAudio: false,
}

const KEY = 'ory-game-settings-v1'
const clampNum = (value: unknown, min: number, max: number, fallback: number): number => {
  const n = Number(value)
  return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : fallback
}

/** One remappable action's key: a single printable char, space, or a named
 *  key (shift/enter/tab/backspace/arrows). Anything else falls back. */
export function sanitiseBind(value: unknown, fallback: string): string {
  if (typeof value !== 'string') return fallback
  const k = value.toLowerCase()
  if (k === ' ') return ' '
  if (/^[a-z0-9]$/.test(k)) return k
  if (['shift', 'enter', 'tab', 'backspace', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright'].includes(k)) return k
  return fallback
}

export interface KeyBindings {
  forward: string; back: string; left: string; right: string
  jump: string; sprint: string; crouch: string
  photo: string; firstPerson: string; autopilot: string; resetLook: string
}

export function keyBindingsOf(settings: GameSettings): KeyBindings {
  return {
    forward: settings.bindForward, back: settings.bindBack,
    left: settings.bindLeft, right: settings.bindRight,
    jump: settings.bindJump, sprint: settings.bindSprint, crouch: settings.bindCrouch,
    photo: settings.bindPhoto, firstPerson: settings.bindFirstPerson,
    autopilot: settings.bindAutopilot, resetLook: settings.bindResetLook,
  }
}

/** Caption text for a chime kind (R2 E1 SFX captions; pure + tested). */
export function captionForChime(kind: string): string {
  if (kind === 'mission') return '[bright chime — mission complete]'
  if (kind === 'levelup') return '[rising chime — level up]'
  return '[soft chime]'
}

/** Human label for a bound key (" " → Space, "w" → W, "shift" → Shift). */
export function bindLabel(key: string): string {
  if (key === ' ') return 'Space'
  if (key.length === 1) return key.toUpperCase()
  return key.charAt(0).toUpperCase() + key.slice(1)
}

export function sanitiseGameSettings(value: unknown): GameSettings {
  const raw = (value ?? {}) as Partial<GameSettings>
  const res = clampNum(raw.resolutionScale, 1, 2, DEFAULT_GAME_SETTINGS.resolutionScale)
  const interactKey = typeof raw.interactKey === 'string' && /^[a-z]$/.test(raw.interactKey.toLowerCase())
    ? raw.interactKey.toLowerCase()
    : DEFAULT_GAME_SETTINGS.interactKey
  const d = DEFAULT_GAME_SETTINGS
  return {
    resolutionScale: res === 1.25 ? 1.25 : res,
    baseFov: clampNum(raw.baseFov, 50, 75, DEFAULT_GAME_SETTINGS.baseFov),
    sensitivity: clampNum(raw.sensitivity, 0.4, 2.2, DEFAULT_GAME_SETTINGS.sensitivity),
    subtitles: raw.subtitles !== false,
    textScale: clampNum(raw.textScale, 90, 130, DEFAULT_GAME_SETTINGS.textScale),
    interactKey,
    bindForward: sanitiseBind(raw.bindForward, d.bindForward),
    bindBack: sanitiseBind(raw.bindBack, d.bindBack),
    bindLeft: sanitiseBind(raw.bindLeft, d.bindLeft),
    bindRight: sanitiseBind(raw.bindRight, d.bindRight),
    bindJump: sanitiseBind(raw.bindJump, d.bindJump),
    bindSprint: sanitiseBind(raw.bindSprint, d.bindSprint),
    bindCrouch: sanitiseBind(raw.bindCrouch, d.bindCrouch),
    bindPhoto: sanitiseBind(raw.bindPhoto, d.bindPhoto),
    bindFirstPerson: sanitiseBind(raw.bindFirstPerson, d.bindFirstPerson),
    bindAutopilot: sanitiseBind(raw.bindAutopilot, d.bindAutopilot),
    bindResetLook: sanitiseBind(raw.bindResetLook, d.bindResetLook),
    captions: raw.captions !== false,
    southpaw: raw.southpaw === true,
    colourBlind: raw.colourBlind === 'protan' || raw.colourBlind === 'deutan' || raw.colourBlind === 'tritan'
      ? raw.colourBlind : 'none',
    dyslexiaFont: raw.dyslexiaFont === true,
    oneHanded: raw.oneHanded === true,
    highContrast: raw.highContrast === true,
    iconMode: raw.iconMode === true,
    reduceMotion: raw.reduceMotion === true,
    reduceFlash: raw.reduceFlash === true,
    muteAudio: raw.muteAudio === true,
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

/** Where the Lane car is parked and whether the player was driving. */
export interface ResumeVehicle {
  driving: boolean
  x: number
  z: number
  yaw: number
}

export type ResumeCameraMode = 'follow' | 'first' | 'photo'
const CAMERA_MODES: ResumeCameraMode[] = ['follow', 'first', 'photo']

/** A seat the player was sitting on (matched by position on resume). */
export interface ResumeSeat {
  x: number
  z: number
}

/**
 * Inside a streamed destination (Priority 1 persistent world): the venue
 * the player is in, their exact world-space spot inside its cell, and the
 * street spot the exit door returns them to. Null while on the city streets.
 */
export interface ResumePlace {
  destinationId: string
  x: number
  z: number
  yaw: number
  pitch: number | null
  returnSpot: { x: number; z: number; yaw: number }
}

/** Local player-position save (Pack 11 resume): versioned, validated on read. */
export interface ResumeSave {
  version: 2
  x: number
  z: number
  yaw: number
  missionId: string | null
  savedAt: number
  /** Car/vehicle state so a parked or mid-drive car survives reload. */
  vehicle: ResumeVehicle | null
  /** Raw Lane-clock seconds so world day, weather and season continue. */
  laneSeconds: number | null
  /** Last camera mode; photo is restored as follow (photo is deliberate). */
  cameraMode: ResumeCameraMode | null
  /** Vertical look angle, so the view doesn't snap on reload. */
  pitch: number | null
  /** Seat the player was sitting on, matched to the nearest seat on resume. */
  seat: ResumeSeat | null
  /** Streamed destination the player is inside, if any (Priority 1). */
  place: ResumePlace | null
}

export interface ResumeSaveInput {
  x: number
  z: number
  yaw: number
  missionId: string | null
  vehicle?: ResumeVehicle | null
  laneSeconds?: number | null
  cameraMode?: ResumeCameraMode | null
  pitch?: number | null
  seat?: ResumeSeat | null
  place?: ResumePlace | null
}

const SAVE_KEY = 'ory-save-v1'
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)

function sanitiseCameraMode(value: unknown): ResumeCameraMode | null {
  return CAMERA_MODES.includes(value as ResumeCameraMode) ? (value as ResumeCameraMode) : null
}

function sanitiseSeat(value: unknown): ResumeSeat | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Partial<ResumeSeat>
  if (!finite(raw.x) || !finite(raw.z)) return null
  return { x: raw.x, z: raw.z }
}

function sanitisePlace(value: unknown): ResumePlace | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Partial<ResumePlace>
  if (typeof raw.destinationId !== 'string' || !raw.destinationId) return null
  if (!finite(raw.x) || !finite(raw.z) || !finite(raw.yaw)) return null
  const spot = raw.returnSpot as Partial<ResumePlace['returnSpot']> | undefined
  if (!spot || !finite(spot.x) || !finite(spot.z) || !finite(spot.yaw)) return null
  return {
    destinationId: raw.destinationId,
    x: raw.x, z: raw.z, yaw: raw.yaw,
    pitch: sanitisePitch(raw.pitch),
    returnSpot: { x: spot.x, z: spot.z, yaw: spot.yaw },
  }
}

const MAX_PITCH = 1.2

function sanitisePitch(value: unknown): number | null {
  if (!finite(value)) return null
  return Math.max(-MAX_PITCH, Math.min(MAX_PITCH, value))
}

function sanitiseVehicle(value: unknown): ResumeVehicle | null {
  if (!value || typeof value !== 'object') return null
  const raw = value as Partial<ResumeVehicle>
  if (!finite(raw.x) || !finite(raw.z) || !finite(raw.yaw)) return null
  return { driving: raw.driving === true, x: raw.x, z: raw.z, yaw: raw.yaw }
}

export function writeResumeSave(save: ResumeSaveInput): void {
  try {
    if (!finite(save.x) || !finite(save.z) || !finite(save.yaw)) return
    const payload: ResumeSave = {
      version: 2,
      x: save.x, z: save.z, yaw: save.yaw,
      missionId: save.missionId ?? null,
      vehicle: sanitiseVehicle(save.vehicle),
      laneSeconds: finite(save.laneSeconds) && save.laneSeconds >= 0 ? save.laneSeconds : null,
      cameraMode: sanitiseCameraMode(save.cameraMode),
      pitch: sanitisePitch(save.pitch),
      seat: sanitiseSeat(save.seat),
      place: sanitisePlace(save.place),
      savedAt: Date.now(),
    }
    globalThis.localStorage?.setItem(SAVE_KEY, JSON.stringify(payload))
  } catch {
    /* storage unavailable: resume is best-effort */
  }
}

/** Forget the local resume point (sign-out, new game). */
export function clearResumeSave(): void {
  try {
    globalThis.localStorage?.removeItem(SAVE_KEY)
  } catch {
    /* storage unavailable: nothing to clear */
  }
}

const LOCAL_DATA_PREFIXES = ['ory-', 'ory.', 'orvyne']

/**
 * Wipe every ORVYNE-owned key from this browser (settings, resume point,
 * journey progress, guest avatar, session token). Used after account
 * deletion so nothing personal lingers on the device. Returns how many keys
 * were removed; never throws when storage is blocked.
 */
export function clearLocalGameData(): number {
  let removed = 0
  try {
    const storage = globalThis.localStorage
    if (!storage) return 0
    const keys: string[] = []
    for (let i = 0; i < storage.length; i += 1) {
      const key = storage.key(i)
      if (key && LOCAL_DATA_PREFIXES.some(prefix => key.startsWith(prefix))) keys.push(key)
    }
    for (const key of keys) {
      storage.removeItem(key)
      removed += 1
    }
  } catch {
    /* storage unavailable: nothing to clear */
  }
  return removed
}

export function readResumeSave(): ResumeSave | null {
  try {
    const raw = globalThis.localStorage?.getItem(SAVE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<ResumeSave>
    // v1 saves only had position + mission; v2 adds the vehicle block.
    const version = (parsed as { version?: unknown }).version
    if (version !== 1 && version !== 2) return null
    if (!finite(parsed.x) || !finite(parsed.z) || !finite(parsed.yaw)) return null
    return {
      version: 2,
      x: parsed.x, z: parsed.z, yaw: parsed.yaw,
      missionId: typeof parsed.missionId === 'string' ? parsed.missionId : null,
      savedAt: finite(parsed.savedAt) ? parsed.savedAt : 0,
      vehicle: sanitiseVehicle(parsed.vehicle),
      laneSeconds: finite(parsed.laneSeconds) && parsed.laneSeconds >= 0 ? parsed.laneSeconds : null,
      cameraMode: sanitiseCameraMode(parsed.cameraMode),
      pitch: sanitisePitch(parsed.pitch),
      seat: sanitiseSeat(parsed.seat),
      place: sanitisePlace(parsed.place),
    }
  } catch {
    return null
  }
}
