import { describe, expect, it } from 'vitest'
import {
  DEFAULT_LUNA_VOICE, listLunaVoices, loadLunaVoiceSettings, lunaVoiceSupported,
  sanitiseLunaVoice, sanitiseSpeechText, saveLunaVoiceSettings, speakLuna, stopLunaVoice,
} from './lunaVoice'

describe('Luna voice settings', () => {
  it('defaults to voice off with the platform default voice', () => {
    expect(DEFAULT_LUNA_VOICE.enabled).toBe(false)
    expect(DEFAULT_LUNA_VOICE.voiceURI).toBe('')
  })

  it('clamps pitch/rate/volume into safe ranges and drops junk', () => {
    expect(sanitiseLunaVoice({ enabled: true, pitch: 9, rate: 0.1, volume: 4, voiceURI: 7 })).toEqual({
      enabled: true, voiceURI: '', pitch: 1.5, rate: 0.7, volume: 1,
    })
    expect(sanitiseLunaVoice(null)).toEqual(DEFAULT_LUNA_VOICE)
    expect(sanitiseLunaVoice('nonsense')).toEqual(DEFAULT_LUNA_VOICE)
  })

  it('loads/saves without browser storage (node env) without throwing', () => {
    saveLunaVoiceSettings({ ...DEFAULT_LUNA_VOICE, enabled: true, pitch: 1.3 })
    expect(loadLunaVoiceSettings().enabled).toBe(false) // no localStorage here
  })
})

describe('Luna speech', () => {
  it('strips chat decoration and caps length', () => {
    expect(sanitiseSpeechText('  “Warm *neutrals*,”  she said. ')).toBe('Warm neutrals, she said.')
    expect(sanitiseSpeechText('x'.repeat(500)).length).toBe(240)
  })

  it('speaks nothing when unsupported or disabled', () => {
    expect(lunaVoiceSupported()).toBe(false) // node env has no speechSynthesis
    expect(listLunaVoices()).toEqual([])
    expect(speakLuna('The café is two streets over.', { ...DEFAULT_LUNA_VOICE, enabled: true })).toBe(false)
    expect(speakLuna('', { ...DEFAULT_LUNA_VOICE, enabled: true })).toBe(false)
    expect(() => stopLunaVoice()).not.toThrow()
  })
})
