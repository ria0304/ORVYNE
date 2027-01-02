import { describe, expect, it } from 'vitest'
import { avatarFromProfile, identityFields, identityKey } from './avatarProfile'

describe('avatar profile', () => {
  it('restores a saved avatar', () => {
    const avatar = avatarFromProfile({
      saved: true, avatar_type: 'elf', primary_color: '#00ff00', secondary_color: '#0000ff',
    })
    expect(identityFields(avatar)).toEqual({
      avatar_type: 'elf', primary_color: '#00ff00', secondary_color: '#0000ff',
    })
  })

  it('falls back safely on bad values', () => {
    const avatar = avatarFromProfile({ avatar_type: 'dragon', primary_color: 'nope' })
    expect(avatar.type).toBe('human')
    expect(avatar.primary).toBe(0x6c5ce7)
  })

  it('changes key only when a saved field changes', () => {
    const base = avatarFromProfile({ avatar_type: 'cat' })
    expect(identityKey({ ...base })).toBe(identityKey(base))
    expect(identityKey({ ...base, primary: 1 })).not.toBe(identityKey(base))
  })
})
