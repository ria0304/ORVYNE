import { describe, expect, it } from 'vitest'
import {
  audioEngine, chordFor, loadAudioSettings, moodForContext,
  sanitiseAudioSettings, saveAudioSettings,
} from './audioEngine'

describe('audio settings (Pack 4)', () => {
  it('defaults all buses on with sane volumes', () => {
    const settings = loadAudioSettings()
    expect(settings.music.on).toBe(true)
    expect(settings.sfx.volume).toBeGreaterThan(0)
  })

  it('clamps volumes and drops junk bus data', () => {
    const settings = sanitiseAudioSettings({
      music: { on: true, volume: 9 },
      ambience: { on: 'yes', volume: -2 },
      sfx: null,
    } as never)
    expect(settings.music.volume).toBe(1)
    expect(settings.ambience.volume).toBe(0)
    expect(settings.sfx.volume).toBeGreaterThan(0)
  })

  it('saves without browser storage without throwing (node env)', () => {
    expect(() => saveAudioSettings(sanitiseAudioSettings(null))).not.toThrow()
  })
})

describe('mood + chords', () => {
  it('maps context to moods', () => {
    expect(moodForContext({ isNight: false, drawer: 'shop' })).toBe('upbeat')
    expect(moodForContext({ isNight: true, drawer: null })).toBe('dreamy')
    expect(moodForContext({ isNight: false, drawer: null })).toBe('calm')
    expect(moodForContext({ isNight: true, drawer: 'shop' })).toBe('upbeat')
  })

  it('chords are deterministic, wrapped and distinct per mood', () => {
    expect(chordFor('calm', 0)).toEqual(chordFor('calm', 4))
    expect(chordFor('calm', 1)).not.toEqual(chordFor('calm', 0))
    expect(chordFor('dreamy', 0)).not.toEqual(chordFor('calm', 0))
    expect(chordFor('event', -1)).toEqual(chordFor('event', 3))
  })
})

describe('engine safety without a browser', () => {
  it('unlock/play are safe no-ops under node', () => {
    expect(audioEngine.unlock()).toBe(false)
    expect(audioEngine.playFootstep('wood')).toBe(false)
    expect(audioEngine.playChime('interact')).toBe(false)
    expect(() => audioEngine.setRain(true)).not.toThrow()
    expect(() => audioEngine.setMood('dreamy')).not.toThrow()
    expect(audioEngine.getMood()).toBe('dreamy')
  })
})
