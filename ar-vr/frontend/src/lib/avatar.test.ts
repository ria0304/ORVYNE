import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createAvatar, type AvatarOutfitPiece } from './avatar'

const props = { type: 'human' as const, primary: 0x112233, secondary: 0x445566 }
const outfit: AvatarOutfitPiece[] = [{ kind: 'top', color: '#ff0000' }]

describe('createAvatar', () => {
  it('updates appearance without replacing the stable body hierarchy', () => {
    const avatar = createAvatar(props, outfit)
    const root = avatar.mesh
    const torso = avatar.mesh.getObjectByName('avatar-torso')
    const head = avatar.mesh.getObjectByName('avatar-head')
    expect(torso).toBeInstanceOf(THREE.Mesh)
    expect(head).toBeInstanceOf(THREE.Mesh)

    avatar.setAppearance({ ...props, primary: 0xff0000 }, [{ kind: 'shoes', color: '#00ff00' }])

    expect(avatar.mesh).toBe(root)
    expect(avatar.mesh.getObjectByName('avatar-torso')).toBe(torso)
    expect(avatar.mesh.getObjectByName('avatar-head')).toBe(head)
    const torsoMaterial = (torso as THREE.Mesh).material as THREE.MeshStandardMaterial
    expect(torsoMaterial.color.getHex()).toBe(0xff0000)
  })

  it('animates limbs while moving and settles them when idle', () => {
    const avatar = createAvatar(props, outfit)
    const arm = avatar.mesh.getObjectByName('avatar-arm-left') as THREE.Group
    const leg = avatar.mesh.getObjectByName('avatar-leg-left') as THREE.Group
    avatar.animate(0.1, { moving: true, speed: 1, onGround: true })
    expect(arm.rotation.x).not.toBe(0)
    expect(leg.rotation.x).not.toBe(0)

    avatar.animate(0.016, { moving: false, onGround: true })
    expect(arm.rotation.x).toBeCloseTo(0, 6)
    expect(leg.rotation.x).toBeCloseTo(0, 6)
  })

  it('poses arms and legs while airborne', () => {
    const avatar = createAvatar(props, outfit)
    const arm = avatar.mesh.getObjectByName('avatar-arm-left') as THREE.Group
    avatar.animate(0.1, { moving: true, speed: 1, onGround: false })
    expect(arm.rotation.x).toBeLessThan(0)
  })
})
