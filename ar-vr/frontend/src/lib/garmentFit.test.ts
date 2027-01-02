import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createAvatar, type AvatarOutfitPiece } from './avatar'
import {
  drapeSkirtGeometry, drapeTorsoGeometry, easeMetresFromCm, fabricPresetFor, LAYER_THICKNESS, layerIndexFor,
  orderPieces, separateLayeredCloth, shapeFor, visiblePieces,
} from './garmentFit'
import { capsuleCollision } from './clothSimulation'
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
    // Hip block + two leg-attached thighs (Priority 2 attachment).
    expect(garmentMeshes(avatar.mesh, 'bottom')).toHaveLength(3)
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

describe('Priority 3 fitting: fabric presets and ease', () => {
  it('maps known fabrics to their cloth presets and defaults unknown ones to cotton', () => {
    expect(fabricPresetFor('silk').bendingStiffness).toBe(0.08)
    expect(fabricPresetFor('Washed Denim').fabric).toBe('denim')
    expect(fabricPresetFor('linen').anisotropy).toBe(0.25)
    expect(fabricPresetFor('mystery-fibre').fabric).toBe('cotton')
    expect(fabricPresetFor(undefined).fabric).toBe('cotton')
  })

  it('grows the torso radius with wearing ease and clamps extremes', () => {
    const regular = shapeFor('top', 0, 0).torsoRadius
    const relaxed = shapeFor('top', 0, 0.04).torsoRadius
    const huge = shapeFor('top', 0, 9).torsoRadius
    expect(relaxed - regular).toBeCloseTo(0.04, 6)
    expect(huge - regular).toBeLessThanOrEqual(0.06 + 1e-9)
  })

  it('converts ease cm to metres with the same clamp as the backend', () => {
    expect(easeMetresFromCm(8)).toBeCloseTo(0.0128, 6)
    expect(easeMetresFromCm(500)).toBe(0.06)
    expect(easeMetresFromCm(-500)).toBe(-0.02)
    expect(easeMetresFromCm(undefined)).toBe(0)
  })

  it('carries fabric and ease from outfit metadata into avatar pieces', () => {
    const fitted = item('top', 't1')
    fitted.metadata = { fabric: 'silk', ease_metres: 0.02 }
    const [piece] = avatarOutfitPieces([fitted])
    expect(piece.fabric).toBe('silk')
    expect(piece.easeMetres).toBeCloseTo(0.02, 6)
  })

  it('drapes a skirt cone: waist anchored, hem moved, nothing collapses', () => {
    const geometry = new THREE.CylinderGeometry(0.19, 0.32, 0.38, 14)
    const before = Float32Array.from(geometry.getAttribute('position').array as ArrayLike<number>)
    drapeSkirtGeometry(geometry, 0.19, 0.32, 'linen')
    const after = geometry.getAttribute('position').array as ArrayLike<number>
    let moved = 0
    let finite = true
    for (let i = 0; i < before.length; i++) {
      if (!Number.isFinite(after[i])) finite = false
      if (Math.abs(after[i] - before[i]) > 1e-6) moved++
    }
    expect(finite).toBe(true)
    expect(moved).toBeGreaterThan(0)
  })

  it('builds a skirt and a dress hem with the cloth solver', () => {
    const skirtAvatar = createAvatar(props, [{ kind: 'skirt', color: 'green', fabric: 'linen' }])
    expect(garmentMeshes(skirtAvatar.mesh, 'skirt')).toHaveLength(1)
    skirtAvatar.dispose()
    const dressAvatar = createAvatar(props, [{ kind: 'dress', color: 'red', fabric: 'silk', easeMetres: 0.02 }])
    const dressMeshes = garmentMeshes(dressAvatar.mesh, 'dress')
    // Torso capsule + draped hem cone + sleeves.
    expect(dressMeshes.length).toBeGreaterThanOrEqual(2)
    dressAvatar.dispose()
  })

  it('tags torso and skirt meshes with live-cloth descriptors and fabric presets', () => {
    const avatar = createAvatar(props, [
      { kind: 'top', color: 'white', fabric: 'denim' },
      { kind: 'skirt', color: 'green', fabric: 'silk' },
    ])
    const torso = garmentMeshes(avatar.mesh, 'top')[0]
    const skirt = garmentMeshes(avatar.mesh, 'skirt')[0]
    const torsoCloth = torso.userData.cloth as { kind: string; bendingStiffness: number }
    const skirtCloth = skirt.userData.cloth as { kind: string; topRadius: number; bendingStiffness: number }
    expect(torsoCloth.kind).toBe('torso')
    expect(torsoCloth.bendingStiffness).toBe(0.5) // denim holds its shape
    expect(skirtCloth.kind).toBe('skirt')
    expect(skirtCloth.topRadius).toBeGreaterThan(0.18)
    expect(skirtCloth.bendingStiffness).toBe(0.08) // silk flows
    avatar.dispose()
  })

  it('builds higher-resolution cloth geometry than the old 14-segment cone', () => {
    const avatar = createAvatar(props, [{ kind: 'skirt', color: 'green' }])
    const skirt = garmentMeshes(avatar.mesh, 'skirt')[0]
    const indexCount = skirt.geometry.getIndex()?.count ?? 0
    // 24 radial x 6 height segments -> well over a thousand indices.
    expect(indexCount).toBeGreaterThan(900)
    avatar.dispose()
  })
})

describe('Priority 2 garment attachment', () => {
  it('attaches earrings and necklaces to the head pivot, trousers to the legs, bag to the arm', () => {
    const avatar = createAvatar(props, [
      { kind: 'bottom', color: 'blue' },
      { kind: 'bag', color: 'tan' },
      { kind: 'accessory', slot: 'earrings', color: 'gold' },
      { kind: 'accessory', slot: 'necklace', color: 'gold' },
    ])
    const byAttach = (attach: string) => {
      const found: THREE.Mesh[] = []
      avatar.mesh.traverse(o => {
        if ((o as THREE.Mesh).isMesh && (o.userData.attach ?? 'body') === attach) found.push(o as THREE.Mesh)
      })
      return found
    }
    expect(byAttach('head').length).toBeGreaterThanOrEqual(3) // 2 earrings + necklace
    expect(byAttach('leg-left').length).toBeGreaterThanOrEqual(1)
    expect(byAttach('leg-right').length).toBeGreaterThanOrEqual(1)
    expect(byAttach('arm-right').some(m => m.name === 'garment-bag')).toBe(true)
    avatar.dispose()
  })

  it('gives a plain top short arm-attached sleeves', () => {
    const avatar = createAvatar(props, [{ kind: 'top', color: 'white' }])
    const sleeves: THREE.Mesh[] = []
    avatar.mesh.traverse(o => {
      if ((o as THREE.Mesh).isMesh && o.name === 'garment-top-sleeve') sleeves.push(o as THREE.Mesh)
    })
    expect(sleeves).toHaveLength(2)
    expect(sleeves.map(m => m.userData.attach).sort()).toEqual(['arm-left', 'arm-right'])
    avatar.dispose()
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

describe('layer E: drape options and layer separation', () => {
  it('accepts extra limb colliders, friction and spin without instability', () => {
    const geometry = new THREE.CapsuleGeometry(0.21, 0.4, 8, 28)
    drapeTorsoGeometry(geometry, 0.21, 'cotton', {
      friction: 0.4,
      spin: { rate: 2, centerX: 0, centerZ: 0 },
      colliders: [capsuleCollision({ x: 0.28, y: 0.6, z: 0 }, { x: 0.28, y: 1.3, z: 0 }, 0.07)],
    })
    const position = geometry.getAttribute('position')
    for (let i = 0; i < position.count * 3; i++) expect(Number.isFinite(position.array[i])).toBe(true)
  })

  it('pushes an upper cloth layer out of a coincident lower layer', () => {
    const make = () => new THREE.BufferGeometry().setAttribute(
      'position', new THREE.Float32BufferAttribute([0, 0, 0, 0.1, 0, 0, 0, 0.1, 0, 0.1, 0.1, 0], 3),
    )
    const lower = make()
    const upper = make()
    separateLayeredCloth(upper, lower, 0.012)
    const upperPos = upper.getAttribute('position')
    const lowerPos = lower.getAttribute('position')
    for (let i = 0; i < upperPos.count; i++) {
      let nearest = Infinity
      for (let j = 0; j < lowerPos.count; j++) {
        nearest = Math.min(nearest, Math.hypot(
          upperPos.getX(i) - lowerPos.getX(j),
          upperPos.getY(i) - lowerPos.getY(j),
          upperPos.getZ(i) - lowerPos.getZ(j),
        ))
      }
      expect(nearest).toBeGreaterThan(0.005)
    }
  })
})
