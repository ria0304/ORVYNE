import { describe, expect, it } from 'vitest'
import { withManualAvatarSpec } from '../../lib/avatarModel'
import { BODY_PRESETS, presetById, presetMatches, presetPatch } from './bodyPresets'

describe('body presets', () => {
  it('maps every preset onto all five body controls', () => {
    for (const preset of BODY_PRESETS) {
      expect(presetPatch(preset)).toEqual({
        height_m: preset.heightM,
        build: preset.build,
        shoulderWidth: preset.shoulderWidth,
        headScale: preset.headScale,
        legLength: preset.legLength,
      })
    }
  })

  it('recognises a body built from a preset and rejects another', () => {
    const spec = withManualAvatarSpec(null, presetPatch(BODY_PRESETS[2]))
    expect(presetMatches(BODY_PRESETS[2], spec.body)).toBe(true)
    expect(presetMatches(BODY_PRESETS[0], spec.body)).toBe(false)
  })

  it('falls back to the standard preset for unknown ids', () => {
    expect(presetById('nope').id).toBe('standard')
  })
})
