import { describe, expect, it } from 'vitest'
import {
  clearResumeSave, DEFAULT_GAME_SETTINGS, loadGameSettings, readResumeSave, sanitiseGameSettings,
  saveGameSettings, writeResumeSave,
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
      })
      const save = readResumeSave()
      expect(save).toMatchObject({
        version: 2, x: 2, z: -4, yaw: 1.2, missionId: 'lane-welcome',
        vehicle: { driving: true, x: 3.4, z: -7, yaw: 0.5 },
        laneSeconds: 1234.5, cameraMode: 'first',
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

      // Malformed vehicle is dropped rather than trusted.
      store.set('ory-save-v1', JSON.stringify({ version: 2, x: 1, z: 9, yaw: 0, vehicle: { x: 'nope' } }))
      expect(readResumeSave()?.vehicle).toBeNull()

      // Signing out forgets the resume point entirely.
      clearResumeSave()
      expect(readResumeSave()).toBeNull()
    } finally {
      Object.defineProperty(globalThis, 'localStorage', { value: original, configurable: true })
    }
  })
})
