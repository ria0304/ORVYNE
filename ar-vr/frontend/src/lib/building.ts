import * as THREE from 'three'
import type { WallCollider } from './collision'
import { FURNITURE_SPECS, restingY, type FurnitureItem, type FurnitureType } from './furniture'
import { roomAtPolygon, type Portal, type SpatialRoom } from './portal'
import { WORLD_LIMIT, type PlayerState } from './player'

export const PLACEMENT_SNAP = 0.5
export const PLACEMENT_REACH = 2.2
export const PLACEMENT_STEP = Math.PI / 8

export interface PlacementMode {
  kind: 'new' | 'move'
  type: FurnitureType
  slot?: number
  itemId?: string
}

export interface PlacementCandidate {
  type: FurnitureType
  position: [number, number, number]
  rotationY: number
  roomId: string
  valid: boolean
  reason: string | null
}

interface Footprint {
  halfX: number
  halfZ: number
  rotationY: number
}

const UP = new THREE.Vector3(0, 1, 0)
const snap = (value: number) => Math.round(value / PLACEMENT_SNAP) * PLACEMENT_SNAP

export function footprintFor(type: FurnitureType, rotationY = 0): Footprint {
  const spec = FURNITURE_SPECS[type]
  let width: number
  let depth: number
  if (spec.shape === 'box') {
    ;[width, , depth] = spec.size
  } else if (spec.shape === 'sphere') {
    width = spec.radius * 2
    depth = spec.radius * 2
  } else {
    ;[width, depth] = spec.size
  }
  // Local half-extents. `rotationY` turns them in `axesFor`, so swapping width and depth here as well would apply
  // the rotation twice and check a turned piece against the wrong rectangle.
  return {
    halfX: width / 2,
    halfZ: depth / 2,
    rotationY,
  }
}

function axesFor(footprint: Footprint) {
  const cos = Math.cos(footprint.rotationY)
  const sin = Math.sin(footprint.rotationY)
  return [
    { x: cos, z: -sin },
    { x: sin, z: cos },
  ]
}

function radiusOnAxis(footprint: Footprint, axis: { x: number; z: number }) {
  const [u, v] = axesFor(footprint)
  return footprint.halfX * Math.abs(axis.x * u.x + axis.z * u.z)
    + footprint.halfZ * Math.abs(axis.x * v.x + axis.z * v.z)
}

function rectanglesOverlap(a: Footprint, aX: number, aZ: number, b: Footprint, bX: number, bZ: number) {
  const deltaX = bX - aX
  const deltaZ = bZ - aZ
  for (const axis of [...axesFor(a), ...axesFor(b)]) {
    const distance = Math.abs(deltaX * axis.x + deltaZ * axis.z)
    if (distance >= radiusOnAxis(a, axis) + radiusOnAxis(b, axis)) return false
  }
  return true
}

function colliderFootprint(collider: WallCollider): Footprint | null {
  const dx = collider.bx - collider.ax
  const dz = collider.bz - collider.az
  const length = Math.hypot(dx, dz)
  if (!Number.isFinite(length) || length <= 0) return null
  return {
    halfX: length / 2,
    halfZ: collider.r,
    rotationY: Math.atan2(-dz, dx),
  }
}

function portalFootprint(portal: Portal): Footprint {
  return {
    halfX: portal.halfWidth,
    halfZ: 0.35,
    rotationY: Math.atan2(-portal.tangent.z, portal.tangent.x),
  }
}

export function validatePlacement(
  type: FurnitureType,
  x: number,
  z: number,
  rotationY: number,
  rooms: readonly SpatialRoom[],
  colliders: readonly WallCollider[],
  portals: readonly Portal[],
  furniture: readonly FurnitureItem[],
  excludeId?: string,
): { valid: boolean; reason: string | null; roomId: string } {
  if (![x, z, rotationY].every(Number.isFinite)) {
    return { valid: false, reason: 'Placement position is not valid', roomId: 'free' }
  }
  if (Math.abs(x) > WORLD_LIMIT || Math.abs(z) > WORLD_LIMIT) {
    return { valid: false, reason: 'Outside world boundary', roomId: 'free' }
  }
  const room = rooms.length ? roomAtPolygon(rooms, x, z) : null
  const roomId = room?.room_id ?? 'free'
  if (rooms.length && !room) {
    return { valid: false, reason: 'Outside room boundaries', roomId }
  }
  const footprint = footprintFor(type, rotationY)
  for (const collider of colliders) {
    const wall = colliderFootprint(collider)
    if (!wall) continue
    const wallX = (collider.ax + collider.bx) / 2
    const wallZ = (collider.az + collider.bz) / 2
    if (rectanglesOverlap(footprint, x, z, wall, wallX, wallZ)) {
      return { valid: false, reason: 'Blocked by a wall', roomId }
    }
  }
  for (const portal of portals) {
    if (!portal.walkable) continue
    const door = portalFootprint(portal)
    if (rectanglesOverlap(footprint, x, z, door, portal.center.x, portal.center.z)) {
      return { valid: false, reason: 'Doors must stay clear', roomId }
    }
  }
  for (const item of furniture) {
    if (item.id === excludeId) continue
    const other = footprintFor(item.type, item.mesh.rotation.y)
    if (rectanglesOverlap(footprint, x, z, other, item.mesh.position.x, item.mesh.position.z)) {
      return { valid: false, reason: 'Overlaps another object', roomId }
    }
  }
  return { valid: true, reason: null, roomId }
}

export function placementCandidateAt(
  type: FurnitureType,
  x: number,
  z: number,
  rotationY: number,
  rooms: readonly SpatialRoom[],
  colliders: readonly WallCollider[],
  portals: readonly Portal[],
  furniture: readonly FurnitureItem[],
  excludeId?: string,
): PlacementCandidate {
  const result = validatePlacement(type, x, z, rotationY, rooms, colliders, portals, furniture, excludeId)
  return {
    type,
    position: [snap(x), restingY(type), snap(z)],
    rotationY,
    roomId: result.roomId,
    valid: result.valid,
    reason: result.reason,
  }
}

export function placementCandidateFromPlayer(
  player: PlayerState,
  mode: PlacementMode,
  rotationY: number,
  rooms: readonly SpatialRoom[],
  colliders: readonly WallCollider[],
  portals: readonly Portal[],
  furniture: readonly FurnitureItem[],
): PlacementCandidate {
  const ahead = new THREE.Vector3(0, 0, -PLACEMENT_REACH).applyAxisAngle(UP, player.yaw)
  return placementCandidateAt(
    mode.type,
    player.position.x + ahead.x,
    player.position.z + ahead.z,
    rotationY,
    rooms,
    colliders,
    portals,
    furniture,
    mode.itemId,
  )
}

export function rotatePlacement(rotationY: number, direction = 1): number {
  return rotationY + direction * PLACEMENT_STEP
}

export function placementKey(candidate: PlacementCandidate): string {
  return [
    candidate.type,
    candidate.position.map(value => value.toFixed(2)).join(','),
    candidate.rotationY.toFixed(3),
    candidate.roomId,
    candidate.valid ? 'valid' : candidate.reason ?? 'invalid',
  ].join('|')
}
