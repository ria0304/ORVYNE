import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import {
  PLACEMENT_STEP,
  footprintFor,
  placementCandidateAt,
  placementCandidateFromPlayer,
  rotatePlacement,
  validatePlacement,
} from './building'
import { createFurniture } from './furniture'
import type { Portal } from './portal'
import { createPlayer } from './player'

const room = {
  room_id: 'living',
  polygon: [[-5, -5], [5, -5], [5, 5], [-5, 5]] as [number, number][],
  center: { x: 0, z: 0 },
  width: 10,
  depth: 10,
  floorId: 'floor',
  elevation: 0,
}

const door: Portal = {
  id: 'door',
  sourceId: 'wall',
  floorId: 'floor',
  elevation: 0,
  kind: 'door',
  center: { x: 0, z: 5 },
  tangent: { x: 1, z: 0 },
  normal: { x: 0, z: 1 },
  width: 1.2,
  halfWidth: 0.6,
  thickness: 0.1,
  sill: 0,
  top: 2.1,
  walkable: true,
  transitional: true,
  roomIds: ['living'],
  needsReview: false,
}

describe('building placement math', () => {
  it('snaps candidates and keeps them at resting height', () => {
    const candidate = placementCandidateAt('lamp', 1.22, -0.71, 0, [], [], [], [])
    expect(candidate.position).toEqual([1, 0.75, -0.5])
    expect(candidate.valid).toBe(true)
  })

  it('rejects placements outside a detected room', () => {
    const candidate = placementCandidateAt('lamp', 8, 0, 0, [room], [], [], [])
    expect(candidate.valid).toBe(false)
    expect(candidate.reason).toBe('Outside room boundaries')
    expect(candidate.roomId).toBe('free')
  })

  it('rejects wall, door and furniture overlaps but allows moving the same item', () => {
    const wall = { ax: 2, az: -2, bx: 2, bz: 2, r: 0.1 }
    const existing = createFurniture('table', [0.5, 0.25, 0.5], 'living', 'user-table')
    expect(validatePlacement('lamp', 2, 0, 0, [], [wall], [], []).reason).toBe('Blocked by a wall')
    expect(validatePlacement('lamp', 0, 5, 0, [], [], [door], []).reason).toBe('Doors must stay clear')
    expect(validatePlacement('lamp', 0.5, 0.5, 0, [], [], [], [existing]).reason).toBe('Overlaps another object')
    expect(validatePlacement('table', 0.5, 0.5, 0, [], [], [], [existing], existing.id).valid).toBe(true)
  })

  it('follows player yaw and rotates in consistent steps', () => {
    const player = createPlayer(new THREE.Vector3(0, 0, 0))
    player.yaw = Math.PI / 2
    const candidate = placementCandidateFromPlayer(player, { kind: 'new', type: 'lamp' }, 0, [], [], [], [])
    expect(candidate.position[0]).toBeLessThan(-1)
    expect(rotatePlacement(0)).toBeCloseTo(PLACEMENT_STEP)
  })

  it('uses the larger rotated footprint for wide objects', () => {
    const aligned = footprintFor('sofa', 0)
    const turned = footprintFor('sofa', Math.PI / 2)
    expect(aligned.halfX).toBe(2)
    expect(aligned.halfZ).toBe(1)
    expect(turned.halfX).toBe(1)
    expect(turned.halfZ).toBe(2)
  })
})
