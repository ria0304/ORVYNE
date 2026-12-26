import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { AVATAR_SURFACES, avatarBodyKey, identityHash, bodyForSurface, lostSavedBody, sameBody, type AvatarSurface } from './avatarIdentity'
import { createAvatar } from './avatar'
import { normalizeAvatarModel } from './avatarModel'
import type { AvatarProps } from '../game/avatar/types'

const spec = normalizeAvatarModel({
  schema: 'orvyne.avatar/1',
  body: { height_m: 1.84, build: 1.1, shoulder_width: 1.05, head_scale: 0.95, leg_length: 1.1 },
  palette: { skin: '#a67358', hair: '#1a1210', top: '#6c5ce7', bottom: '#23283a', accent: '#a29bfe' },
  hair: { style: 'long', color: '#1a1210' },
  fingerprint: 'abc123',
})

const saved: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe, modelSpec: spec }

describe('avatar body identity', () => {
  it('gives every surface the identical body', () => {
    const keys = AVATAR_SURFACES.map(surface => avatarBodyKey(bodyForSurface(saved, surface)))
    expect(new Set(keys).size).toBe(1)
  })

  it('gives every surface the identical identity hash', () => {
    const hashes = AVATAR_SURFACES.map(surface => identityHash(bodyForSurface(saved, surface)))
    expect(new Set(hashes).size).toBe(1)
  })

  it('changes when the saved body changes, but not for outfit-only changes', () => {
    const taller = normalizeAvatarModel({ ...(spec as object), body: { ...spec!.body, height_m: 1.6 } })
    expect(sameBody(saved, { ...saved, modelSpec: taller })).toBe(false)
    expect(sameBody(saved, { ...saved, primary: 0xff0000 })).toBe(false)
    expect(sameBody(saved, { ...saved })).toBe(true)
  })

  it('detects a copy that dropped the saved model spec', () => {
    const partial = { type: saved.type, primary: saved.primary, secondary: saved.secondary }
    expect(lostSavedBody(saved, partial)).toBe(true)
    expect(sameBody(saved, partial as AvatarProps)).toBe(false)
    expect(lostSavedBody(saved, saved)).toBe(false)
  })

  it('draws the same proportions on every surface mesh', () => {
    const heights = AVATAR_SURFACES.map(surface => {
      const avatar = createAvatar(bodyForSurface(saved, surface), [])
      const body = new THREE.Box3().setFromObject(avatar.mesh)
      const size = body.getSize(new THREE.Vector3())
      avatar.dispose()
      return [size.x.toFixed(4), size.y.toFixed(4), size.z.toFixed(4)].join(',')
    })
    expect(new Set(heights).size).toBe(1)
  })

  it('identity hash is consistent across world, TryOn, WYA wardrobe, mirror, and photo-mode', () => {
    const surfaces: AvatarSurface[] = ['home', 'street', 'mall', 'fitting-room', 'wardrobe', 'jewellery', 'studio', 'mirror', 'photo-mode']
    const hash = identityHash(bodyForSurface(saved, surfaces[0]))
    for (const s of surfaces.slice(1)) {
      expect(identityHash(bodyForSurface(saved, s))).toBe(hash)
    }
  })
})
