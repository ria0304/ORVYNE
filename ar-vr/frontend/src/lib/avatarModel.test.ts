import { describe, expect, it } from 'vitest'
import { defaultAvatarSpec, normalizeAvatarModel, withManualAvatarSpec } from './avatarModel'

describe('defaultAvatarSpec', () => {
  it('produces a valid neutral parametric body', () => {
    const spec = defaultAvatarSpec()
    expect(spec.schema).toBe('orvyne.avatar/1')
    expect(spec.method).toBe('manual-parametric-v1')
    expect(spec.body.height_m).toBe(1.72)
    expect(spec.hair.style).toBe('medium')
    expect(normalizeAvatarModel(spec)).toEqual(spec)
  })
})

describe('withManualAvatarSpec', () => {
  it('starts from the default body when there is no generated spec', () => {
    const spec = withManualAvatarSpec(null, { skin: '#8d5524', height_m: 1.9 })
    expect(spec.palette.skin).toBe('#8d5524')
    expect(spec.body.height_m).toBe(1.9)
    expect(spec.method).toBe('manual-parametric-v1')
  })

  it('keeps an existing generated method while applying edits', () => {
    const base = defaultAvatarSpec()
    base.method = 'photo-derived-parametric-v1'
    const spec = withManualAvatarSpec(base, { hairStyle: 'long', build: 1.1 })
    expect(spec.method).toBe('photo-derived-parametric-v1')
    expect(spec.hair.style).toBe('long')
    expect(spec.body.build).toBe(1.1)
  })

  it('clamps out-of-range body values through the shared normaliser', () => {
    const spec = withManualAvatarSpec(null, { height_m: 3.5, build: 0.1 })
    expect(spec.body.height_m).toBe(2.1)
    expect(spec.body.build).toBe(0.8)
  })

  it('falls back for invalid colours and hair styles', () => {
    const spec = withManualAvatarSpec(null, { skin: 'red', hairColor: '#zzz' })
    expect(spec.palette.skin).toMatch(/^#[0-9a-f]{6}$/)
    expect(spec.hair.color).toMatch(/^#[0-9a-f]{6}$/)
  })

  it('does not mutate the base spec', () => {
    const base = defaultAvatarSpec()
    const before = JSON.stringify(base)
    withManualAvatarSpec(base, { height_m: 1.5 })
    expect(JSON.stringify(base)).toBe(before)
  })
})
