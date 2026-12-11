import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createAvatar, type AvatarOutfitPiece } from './avatar'
import { LAYER_THICKNESS, layerIndexFor, orderPieces, shapeFor, visiblePieces } from './garmentFit'
import { avatarOutfitPieces, normalizeAvatarOutfit, upsertAvatarOutfitItem, type AvatarOutfitItem } from './avatarOutfit'

const props = { type: 'human' as const, primary: 0x112233, secondary: 0x445566 }
const item = (slot: AvatarOutfitItem['slot'], id: string, color = 'red'): AvatarOutfitItem =>
  ({ slot, source: 'wya', item_id: id, name: id, category: slot, color, metadata: {} })

const garmentMeshes = (root: THREE.Object3D, kind: string) => {
  const found: THREE.Mesh[] = []
  root.traverse(o => { if ((o as THREE.Mesh).isMesh && o.name === `garment-${kind}`) found.push(o as THREE.Mesh) })
  return found
}

describe('garment layering (2.2)', () => {
  it('puts the outer layer outside the top by one cloth thickness', () => {
    expect(layerIndexFor('top')).toBe(0)
    expect(layerIndexFor('outer')).toBe(1)
    expect(shapeFor('outer').torsoRadius - shapeFor('top').torsoRadius).toBeCloseTo(LAYER_THICKNESS, 6)
  })

  it('orders bottom, dress, top, outer', () => {
    const order = orderPieces([{ kind: 'outer' }, { kind: 'top' }, { kind: 'bottom' }] as const).map(p => p.kind)
    expect(order).toEqual(['bottom', 'top', 'outer'])
  })

  it('hides a top and bottom under a dress but keeps an outer layer', () => {
    const kinds = visiblePieces([{ kind: 'top' }, { kind: 'bottom' }, { kind: 'dress' }, { kind: 'outer' }] as const).map(p => p.kind)
    expect(kinds).toEqual(['dress', 'outer'])
  })

  it('renders a layered top, bottom and outer as separate, non-coplanar meshes', () => {
    const outfit: AvatarOutfitPiece[] = [{ kind: 'outer', color: 'black' }, { kind: 'top', color: 'white' }, { kind: 'bottom', color: 'blue' }]
    const avatar = createAvatar(props, outfit)
    const top = garmentMeshes(avatar.mesh, 'top')[0]
    const outer = garmentMeshes(avatar.mesh, 'outer')[0]
    expect(garmentMeshes(avatar.mesh, 'bottom')).toHaveLength(1)
    const radius = (m: THREE.Mesh) => (m.geometry as THREE.CapsuleGeometry).parameters.radius
    expect(radius(outer)).toBeGreaterThan(radius(top))
    expect(outer.renderOrder).toBeGreaterThan(top.renderOrder)
    expect((outer.material as THREE.MeshStandardMaterial).polygonOffset).toBe(true)
    avatar.dispose()
  })

  it('draws jewellery alongside a full layered outfit (more than four pieces)', () => {
    const items = [item('top', 't'), item('bottom', 'b'), item('outer', 'o'), item('shoes', 's'), item('necklace', 'n')]
    const avatar = createAvatar(props, avatarOutfitPieces(items))
    expect(garmentMeshes(avatar.mesh, 'accessory')).toHaveLength(1)
    expect(garmentMeshes(avatar.mesh, 'shoes')).toHaveLength(2)
    avatar.dispose()
  })

  it('keeps a layered outfit through save and restore', () => {
    let worn: AvatarOutfitItem[] = []
    for (const next of [item('top', 't'), item('bottom', 'b'), item('outer', 'o')]) worn = upsertAvatarOutfitItem(worn, next)
    const restored = normalizeAvatarOutfit({ items: JSON.parse(JSON.stringify(worn)) })
    expect(restored.map(i => i.slot).sort()).toEqual(['bottom', 'outer', 'top'])
    expect(avatarOutfitPieces(restored).map(p => p.kind)).toEqual(['bottom', 'top', 'outer'])
  })
})

describe('cloth drape integration', () => {
  it('drapes the torso garment mesh without letting it enter the body', () => {
    const avatar = createAvatar(props, [{ kind: 'top', color: 'white' }])
    const mesh = garmentMeshes(avatar.mesh, 'top')[0]
    const position = mesh.geometry.getAttribute('position')
    const parameters = (mesh.geometry as THREE.CapsuleGeometry).parameters
    let moved = 0
    for (let i = 0; i < position.count; i++) {
      if (position.getY(i) > 0.18) continue // pinned shoulders are anchors
      moved += 1
      const radius = Math.hypot(position.getX(i) / parameters.radius, position.getZ(i) / (parameters.radius * 0.62))
      if (radius < 1 - 1e-3) moved = -1
    }
    // Free vertices were processed and none ended up inside the torso ellipse.
    expect(moved).toBeGreaterThan(0)
    avatar.dispose()
  })
})
