import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { pickInteractive } from './picking'

const rayForward = () => {
  const raycaster = new THREE.Raycaster()
  raycaster.set(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -1))
  return raycaster
}

const tagged = (kind: 'wardrobe' | 'furniture' | 'jewellery' | 'npc', id: string | null, z: number) => {
  const group = new THREE.Group()
  if (kind === 'wardrobe') group.userData.wardrobeItemId = id
  if (kind === 'furniture') group.userData.furnitureId = id
  if (kind === 'npc') group.userData.npcId = id
  if (kind === 'jewellery') group.userData.jewellery = true
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.2), new THREE.MeshBasicMaterial())
  mesh.position.z = z
  group.add(mesh)
  return group
}

describe('pickInteractive', () => {
  it('resolves a tag from an ancestor of the hit mesh', () => {
    const root = tagged('wardrobe', 'wya-tee', -1)
    expect(pickInteractive(rayForward(), [root])).toMatchObject({ kind: 'wardrobe', id: 'wya-tee' })
  })

  it('skips untagged hits and prefers the nearest tagged object', () => {
    const wall = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.2), new THREE.MeshBasicMaterial())
    wall.position.z = -0.5
    const furniture = tagged('furniture', 'furn-1', -1)
    const wardrobe = tagged('wardrobe', 'wya-tee', -2)
    const pick = pickInteractive(rayForward(), [wall, furniture, wardrobe])
    expect(pick).toMatchObject({ kind: 'furniture', id: 'furn-1' })
  })

  it('picks a world inhabitant by its tag', () => {
    const root = tagged('npc', 'lumi', -1)
    expect(pickInteractive(rayForward(), [root])).toMatchObject({ kind: 'npc', id: 'lumi' })
  })

  it('does not pick tagged objects hidden behind occluders', () => {
    const wall = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 0.2), new THREE.MeshBasicMaterial())
    wall.position.z = -0.5
    const furniture = tagged('furniture', 'furn-hidden', -1)
    expect(pickInteractive(rayForward(), [furniture], [wall])).toBeNull()
  })

  it('recognizes jewellery and returns null for an empty ray', () => {
    const jewellery = tagged('jewellery', null, -1)
    expect(pickInteractive(rayForward(), [jewellery])?.kind).toBe('jewellery')
    expect(pickInteractive(rayForward(), [])).toBeNull()
  })
})
