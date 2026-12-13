import * as THREE from 'three'
import type { GarmentKind } from './garment'
import { ellipseCollision, relaxCloth } from './clothSimulation'

/**
 * Phase 2.2 — garment fitting and layering.
 *
 * The avatar body (torso, legs, arms) is a scaled group, so a garment parented to it inherits the saved proportions
 * (height, build, shoulders, legs). What was missing was layering: a top and an outer layer were the same capsule at
 * the same radius, so they z-fought. Here each garment gets a layer index; every layer sits a fixed thickness outside
 * the one beneath it, and materials are polygon-offset so layers never flicker.
 *
 * Honest scope: parametric shapes sized to the avatar, not a cloth simulation.
 */
export type AttachPoint = 'body' | 'arm-left' | 'arm-right' | 'leg-left' | 'leg-right'

export type LayerRole = 'base' | 'outer' | 'accessory'

/** Metres of cloth thickness added per layer. */
export const LAYER_THICKNESS = 0.022

export function layerIndexFor(kind: GarmentKind): number {
  return kind === 'outer' ? 1 : 0
}

export function layerRoleFor(kind: GarmentKind): LayerRole {
  if (kind === 'outer') return 'outer'
  if (kind === 'accessory' || kind === 'bag' || kind === 'shoes') return 'accessory'
  return 'base'
}

export interface LayeredPiece { kind: GarmentKind; color?: string; name?: string }

/** Draw order: base garments first, outer last, so renderOrder and radius both grow with the layer. */
export function orderPieces<T extends { kind: GarmentKind }>(pieces: readonly T[]): T[] {
  const rank = (kind: GarmentKind) => kind === 'bottom' || kind === 'skirt' ? 0 : kind === 'dress' ? 1 : kind === 'top' ? 2 : kind === 'outer' ? 3 : 4
  return [...pieces].sort((a, b) => rank(a.kind) - rank(b.kind))
}

/**
 * A dress covers the top and bottom, so a top or bottom worn with a dress is hidden underneath it. Only the dress and
 * any outer layer are drawn; the hidden pieces stay in the saved outfit untouched.
 */
export function visiblePieces<T extends { kind: GarmentKind }>(pieces: readonly T[]): T[] {
  const hasDress = pieces.some(piece => piece.kind === 'dress')
  return orderPieces(pieces).filter(piece => !(hasDress && (piece.kind === 'top' || piece.kind === 'bottom' || piece.kind === 'skirt')))
}

export interface GarmentShape {
  /** Capsule/cylinder radius for the torso covering, before layering. */
  torsoRadius: number
  torsoLength: number
  sleeveRadius: number
  /** Extra thickness from the layer index. */
  layerOffset: number
}

export function shapeFor(kind: GarmentKind, layer = layerIndexFor(kind)): GarmentShape {
  const layerOffset = layer * LAYER_THICKNESS
  return {
    torsoRadius: 0.21 + layerOffset,
    torsoLength: 0.4,
    sleeveRadius: 0.07 + layerOffset,
    layerOffset,
  }
}

/**
 * Drape one garment geometry over the body: the upper vertices are pinned at the
 * shoulders, gravity pulls the rest down, structural edges resist stretching,
 * bending constraints give the fabric stiffness, the torso ellipse keeps it
 * outside the body and the spatial-hash self-collision pass stops folds from
 * passing through one another. This is a real position-based relaxation, not a
 * production cloth engine with fabric anisotropy.
 */
export function drapeTorsoGeometry(geometry: THREE.BufferGeometry, torsoRadius: number): void {
  const position = geometry.getAttribute('position')
  const index = geometry.getIndex()
  if (!position || !index) return
  const draped = relaxCloth(position.array as ArrayLike<number>, index.array as ArrayLike<number>, {
    isPinned: (_index, point) => point.y > 0.18,
    collide: ellipseCollision(torsoRadius, torsoRadius * 0.62),
    quality: 'balanced',
    steps: 18,
    iterations: 3,
    bendingStiffness: 0.18,
    anisotropy: 0.25,
    selfCollision: true,
    selfCollisionDistance: 0.012,
    selfCollisionStiffness: 0.6,
  })
  ;(position.array as Float32Array).set(draped)
  position.needsUpdate = true
  geometry.computeVertexNormals()
  geometry.computeBoundingSphere()
}

function place(geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number, name: string, renderOrder: number, attach: AttachPoint = 'body') {
  const item = new THREE.Mesh(geometry, material)
  item.position.set(x, y, z)
  item.castShadow = true
  item.receiveShadow = true
  item.name = name
  item.renderOrder = renderOrder
  item.userData.attach = attach
  return item
}

/** Stop coplanar layers from flickering: later layers win the depth test. */
export function layerMaterial(material: THREE.MeshStandardMaterial, layer: number): THREE.MeshStandardMaterial {
  material.polygonOffset = true
  material.polygonOffsetFactor = -layer
  material.polygonOffsetUnits = -layer
  return material
}

/** Build the meshes for one garment at its layer. All geometry is relative to the avatar body origin. */
/**
 * Parts carry `userData.attach`, the joint they ride on, so clothing and jewellery follow the animation:
 * sleeves swing with the arms, shoes with the legs, rings and bracelets with the hand. Positions are relative to that
 * joint and equal the old body-space positions when the avatar is at rest.
 */
export function buildGarmentMeshes(kind: GarmentKind, material: THREE.MeshStandardMaterial, layer = layerIndexFor(kind), slot?: string): THREE.Mesh[] {
  const shape = shapeFor(kind, layer)
  const order = 10 + layer
  const mat = () => layerMaterial(material.clone(), layer)
  const name = `garment-${kind}`
  if (kind === 'shoes') {
    return [-1, 1].map(side => place(new THREE.BoxGeometry(0.16, 0.1, 0.26), mat(), 0, 0.06 - 0.7, 0.05, name, order, side < 0 ? 'leg-left' : 'leg-right'))
  }
  if (kind === 'bottom' || kind === 'skirt') {
    const pad = shape.layerOffset
    return [place(
      kind === 'skirt' ? new THREE.CylinderGeometry(0.19 + pad, 0.32 + pad, 0.38, 14) : new THREE.BoxGeometry(0.38 + pad * 2, 0.4, 0.24 + pad * 2),
      mat(), 0, 0.55, 0, name, order,
    )]
  }
  if (kind === 'bag') return [place(new THREE.BoxGeometry(0.22, 0.22, 0.12), mat(), 0.32, 0.92, 0, name, order)]
  if (kind === 'accessory') {
    if (slot === 'bracelet' || slot === 'ring') {
      const ring = slot === 'ring'
      const part = place(new THREE.TorusGeometry(ring ? 0.032 : 0.062, ring ? 0.01 : 0.012, 8, 20), mat(), 0, ring ? -0.5 : -0.4, 0, `${name}-${slot}`, order, 'arm-right')
      part.rotation.x = Math.PI / 2
      return [part]
    }
    if (slot === 'earrings') {
      return [-1, 1].map(side => place(new THREE.SphereGeometry(0.014, 8, 8), mat(), side * 0.172, 1.45, 0, `${name}-earring`, order))
    }
    return [place(new THREE.TorusGeometry(0.08, 0.014, 8, 20), mat(), 0, 1.42, 0.12, name, order)]
  }
  const torsoGeometry = new THREE.CapsuleGeometry(shape.torsoRadius, shape.torsoLength, 6, 16)
  drapeTorsoGeometry(torsoGeometry, shape.torsoRadius)
  const torso = place(torsoGeometry, mat(), 0, 0.96, 0, name, order)
  torso.userData.clothTorso = true
  const meshes = [torso]
  if (kind === 'outer' || kind === 'dress') {
    for (const side of [-1, 1]) meshes.push(place(new THREE.CapsuleGeometry(shape.sleeveRadius, 0.38, 4, 8), mat(), 0, 1.02 - 1.25, 0, `${name}-sleeve`, order, side < 0 ? 'arm-left' : 'arm-right'))
  }
  return meshes
}
