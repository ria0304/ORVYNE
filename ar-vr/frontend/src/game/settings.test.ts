import { describe, expect, it } from 'vitest'
import {
  bindLabel, captionForChime, clearLocalGameData, clearResumeSave, DEFAULT_GAME_SETTINGS, loadGameSettings,
  readResumeSave, sanitiseBind, sanitiseGameSettings, saveGameSettings, writeResumeSave,
} from './settings'

describe('game settings (F11.2)', () => {
  it('defaults are sane', () => {
    expect(DEFAULT_GAME_SETTINGS.baseFov).toBe(58)
    expect(DEFAULT_GAME_SETTINGS.interactKey).toBe('e')
    expect(loadGameSettings()).toEqual(DEFAULT_GAME_SETTINGS)
  })

  it('clamps every numeric field and validates the key', () => {
    const clean = sanitiseGameSettings({
      resolutionScale: 9, baseFov: 10, sensitivity: 99, textScale: 400,
      interactKey: 'F', subtitles: false, southpaw: true,
    } as never)
    expect(clean.resolutionScale).toBe(2)
    expect(clean.baseFov).toBe(50)
    expect(clean.sensitivity).toBe(2.2)
    expect(clean.textScale).toBe(130)
    expect(clean.interactKey).toBe('f')
    expect(clean.subtitles).toBe(false)
    expect(clean.southpaw).toBe(true)
    expect(sanitiseGameSettings({ interactKey: 'Enter' } as never).interactKey).toBe('e')
    expect(sanitiseGameSettings({ colourBlind: 'deutan' } as never).colourBlind).toBe('deutan')
    expect(sanitiseGameSettings({ colourBlind: 'rainbow' } as never).colourBlind).toBe('none')
    expect(sanitiseGameSettings({ dyslexiaFont: true, oneHanded: true, highContrast: true } as never))
      .toMatchObject({ dyslexiaFont: true, oneHanded: true, highContrast: true })
    expect(sanitiseGameSettings(null)).toEqual(DEFAULT_GAME_SETTINGS)
  })

  it('sanitises full-remap binds and captions (R2 E1)', () => {
    const clean = sanitiseGameSettings({
      bindForward: 'I', bindJump: 'Enter', bindSprint: 'SHIFT', bindPhoto: 'banana',
      bindCrouch: 42, captions: false,
    } as never)
    expect(clean.bindForward).toBe('i')
    expect(clean.bindJump).toBe('enter')
    expect(clean.bindSprint).toBe('shift')
    expect(clean.bindPhoto).toBe('p') // junk falls back to default
    expect(clean.bindCrouch).toBe('c')
    expect(clean.captions).toBe(false)
    expect(sanitiseBind(' ', 'w')).toBe(' ')
    expect(sanitiseBind('ArrowLeft', 'a')).toBe('arrowleft')
    expect(sanitiseBind(undefined, 'p')).toBe('p')
    expect(bindLabel(' ')).toBe('Space')
    expect(bindLabel('w')).toBe('W')
    expect(bindLabel('shift')).toBe('Shift')
    expect(captionForChime('mission')).toContain('mission complete')
    expect(captionForChime('levelup')).toContain('level up')
    expect(captionForChime('interact')).toContain('chime')
  })

  it('saves without storage without throwing (node env)', () => {
    expect(() => saveGameSettings(sanitiseGameSettings(null))).not.toThrow()
    expect(() => writeResumeSave({ x: 1, z: 2, yaw: 0, missionId: null })).not.toThrow()
    expect(readResumeSave()).toBeNull()
  })

  it('round-trips position and vehicle state, and migrates v1 saves', () => {
    const store = new Map<string, string>()
    const stub = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => { store.set(k, v) },
      removeItem: (k: string) => { store.delete(k) },
    }
    const original = globalThis.localStorage
    Object.defineProperty(globalThis, 'localStorage', { value: stub, configurable: true })
    try {
      writeResumeSave({
        x: 2, z: -4, yaw: 1.2, missionId: 'lane-welcome',
        vehicle: { driving: true, x: 3.4, z: -7, yaw: 0.5 },
        laneSeconds: 1234.5,
        cameraMode: 'first',
        pitch: 0.4,
        seat: { x: 2.2, z: 8.8 },
      })
      const save = readResumeSave()
      expect(save).toMatchObject({
        version: 2, x: 2, z: -4, yaw: 1.2, missionId: 'lane-welcome',
        vehicle: { driving: true, x: 3.4, z: -7, yaw: 0.5 },
        laneSeconds: 1234.5, cameraMode: 'first',
        pitch: 0.4, seat: { x: 2.2, z: 8.8 },
      })

      // v1 payload (no vehicle) is accepted and normalised to v2.
      store.set('ory-save-v1', JSON.stringify({ version: 1, x: 1, z: 9, yaw: 0, missionId: null, savedAt: 5 }))
      expect(readResumeSave()).toMatchObject({ version: 2, x: 1, z: 9, vehicle: null, laneSeconds: null })

      // A negative/NaN clock is discarded rather than resumed into the past.
      writeResumeSave({ x: 1, z: 9, yaw: 0, missionId: null, laneSeconds: -5 })
      expect(readResumeSave()?.laneSeconds).toBeNull()

      // Unknown camera modes fall back to null instead of being trusted.
      store.set('ory-save-v1', JSON.stringify({ version: 2, x: 1, z: 9, yaw: 0, cameraMode: 'orbital' }))
      expect(readResumeSave()?.cameraMode).toBeNull()

      // Pitch is clamped and a malformed seat is dropped.
      writeResumeSave({ x: 1, z: 9, yaw: 0, missionId: null, pitch: 9, seat: { x: 1 } as never })
      expect(readResumeSave()).toMatchObject({ pitch: 1.2, seat: null })

      // Malformed vehicle is dropped rather than trusted.
      store.set('ory-save-v1', JSON.stringify({ version: 2, x: 1, z: 9, yaw: 0, vehicle: { x: 'nope' } }))
      expect(readResumeSave()?.vehicle).toBeNull()

      // Priority 1: a streamed-venue place round-trips exactly (venue spot,
      // pitch and street return), and a malformed place is dropped.
      writeResumeSave({
        x: 446, z: 210, yaw: 1.1, missionId: null, pitch: 0.3,
        vehicle: { driving: false, x: 24, z: -20, yaw: 0 },
        place: {
          destinationId: 'jewellery-district', x: 446, z: 210, yaw: 1.1, pitch: 0.3,
          returnSpot: { x: 27.7, z: -10, yaw: Math.PI / 2 },
        },
      })
      expect(readResumeSave()?.place).toMatchObject({
        destinationId: 'jewellery-district', x: 446, z: 210, yaw: 1.1, pitch: 0.3,
        returnSpot: { x: 27.7, z: -10 },
      })
      store.set('ory-save-v1', JSON.stringify({
        version: 2, x: 1, z: 9, yaw: 0,
        place: { destinationId: 'jewellery-district', x: 'nope' },
      }))
      expect(readResumeSave()?.place).toBeNull()
      // Pre-place saves read as on the streets.
      store.set('ory-save-v1', JSON.stringify({ version: 2, x: 1, z: 9, yaw: 0 }))
      expect(readResumeSave()?.place).toBeNull()

      // Signing out forgets the resume point entirely.
      clearResumeSave()
      expect(readResumeSave()).toBeNull()
    } finally {
      Object.defineProperty(globalThis, 'localStorage', { value: original, configurable: true })
    }
  })
})

describe('account data wipe', () => {
  it('removes only ORVYNE-owned keys and never throws without storage', () => {
    const store = new Map<string, string>([
      ['ory-save-v1', '{}'],
      ['ory-guest-avatar', '{}'],
      ['ory-intro-seen', '1'],
      ['ory-audio-buses', '{}'],
      ['orvyne_token', 'jwt'],
      ['orvyne.journey.v1.u1', '{}'],
      ['other-app-key', 'keep me'],
      ['some-prefix-ory-value', 'keep me too'],
    ])
    const stub = {
      get length() { return store.size },
      key: (i: number) => Array.from(store.keys())[i] ?? null,
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => { store.set(k, v) },
      removeItem: (k: string) => { store.delete(k) },
    }
    const original = globalThis.localStorage
    Object.defineProperty(globalThis, 'localStorage', { value: stub, configurable: true })
    try {
      expect(clearLocalGameData()).toBe(6)
      expect(Array.from(store.keys())).toEqual(['other-app-key', 'some-prefix-ory-value'])
      expect(clearLocalGameData()).toBe(0)
    } finally {
      Object.defineProperty(globalThis, 'localStorage', { value: original, configurable: true })
    }
    expect(() => clearLocalGameData()).not.toThrow()
  })
})
