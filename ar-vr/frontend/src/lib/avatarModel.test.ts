import { describe, expect, it } from 'vitest'
import { DEFAULT_AVATAR_FACE, defaultAvatarSpec, normalizeAvatarFace, normalizeAvatarModel, withManualAvatarSpec } from './avatarModel'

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

describe('avatar face (Priority 2)', () => {
  it('defaults legacy specs without a face section', () => {
    expect(normalizeAvatarFace(undefined)).toEqual(DEFAULT_AVATAR_FACE)
    expect(normalizeAvatarFace({ brow: 'bogus', nose_scale: 9, blush: 'yes' })).toEqual({
      ...DEFAULT_AVATAR_FACE, nose_scale: 1.3,
    })
    const legacy = { ...defaultAvatarSpec() }
    delete (legacy as { face?: unknown }).face
    expect(normalizeAvatarModel(legacy)?.face).toEqual(DEFAULT_AVATAR_FACE)
  })

  it('round-trips a custom face through manual edits and normalisation', () => {
    const spec = withManualAvatarSpec(null, {
      face: { brow: 'arched', nose_scale: 1.22, mouth: 'full', eye_color: '#2E4A6B', blush: true },
    })
    expect(spec.face).toEqual({ brow: 'arched', nose_scale: 1.22, mouth: 'full', eye_color: '#2e4a6b', blush: true })
    expect(normalizeAvatarModel(spec)?.face).toEqual(spec.face)
  })

  it('round-trips optional cheek/jaw details and can clear them', () => {
    const spec = withManualAvatarSpec(null, {
      face: { cheek_color: '#D98F8F', jaw_definition: true, jaw_color: '#B9A27E' },
    })
    expect(spec.face).toMatchObject({ cheek_color: '#d98f8f', jaw_definition: true, jaw_color: '#b9a27e' })
    expect(normalizeAvatarModel(spec)?.face).toMatchObject({ cheek_color: '#d98f8f', jaw_definition: true, jaw_color: '#b9a27e' })
    const cleared = withManualAvatarSpec(spec, {
      face: { cheek_color: undefined, jaw_definition: false, jaw_color: undefined },
    })
    expect(cleared.face).not.toHaveProperty('cheek_color')
    expect(cleared.face?.jaw_definition).toBe(false)
    expect(cleared.face).not.toHaveProperty('jaw_color')
  })

  it('clamps nose scale and rejects bad enum / colour values', () => {
    const face = normalizeAvatarFace({ brow: 'worried', nose_scale: 0.2, mouth: 'grin', eye_color: 'blue', blush: 1 })
    expect(face).toEqual({ brow: 'soft', nose_scale: 0.8, mouth: 'soft', eye_color: DEFAULT_AVATAR_FACE.eye_color, blush: false })
  })
})
