import { describe, expect, it } from 'vitest'
import {
  DEFAULT_GAME_SETTINGS, loadGameSettings, readResumeSave, sanitiseGameSettings,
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
})
