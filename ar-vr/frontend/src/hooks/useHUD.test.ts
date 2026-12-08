import { describe, expect, it } from 'vitest'
import { DEFAULT_WORLD_SETTINGS, loadWorldSettings } from './useHUD'

describe('loadWorldSettings', () => {
  it('returns defaults when storage is empty', () => {
    const settings = loadWorldSettings({ getItem: () => null })
    expect(settings.showMinimap).toBe(DEFAULT_WORLD_SETTINGS.showMinimap)
    expect(settings.audioEnabled).toBe(true)
    expect(settings.graphicsQuality).toBe('high')
  })

  it('clamps and sanitizes persisted values', () => {
    const settings = loadWorldSettings({
      getItem: () => JSON.stringify({
        showMinimap: false,
        showCoords: true,
        sensitivity: 99,
        masterVolume: -1,
        ambientVolume: 2,
        graphicsQuality: 'bad',
        audioEnabled: false,
        reducedMotion: true,
        notifications: false,
      }),
    })
    expect(settings.showMinimap).toBe(false)
    expect(settings.showCoords).toBe(true)
    expect(settings.sensitivity).toBe(3)
    expect(settings.masterVolume).toBe(0)
    expect(settings.ambientVolume).toBe(1)
    expect(settings.graphicsQuality).toBe('high')
    expect(settings.audioEnabled).toBe(false)
    expect(settings.reducedMotion).toBe(true)
    expect(settings.notifications).toBe(false)
  })
})
