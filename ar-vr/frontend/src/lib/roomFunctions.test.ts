import { describe, expect, it } from 'vitest'
import { applyRoomAssignments, functionIcon, functionLabel, normalizeRoomFunction } from './roomFunctions'
import type { SpatialRoom } from './portal'

const room: SpatialRoom = {
  room_id: 'r1',
  room_name: 'Room A',
  polygon: [[0, 0], [1, 0], [1, 1], [0, 1]],
  center: { x: 0.5, z: 0.5 },
  width: 1,
  depth: 1,
  floorId: 'f1',
  elevation: 0,
}

describe('room functions', () => {
  it('normalizes aliases and labels', () => {
    expect(normalizeRoomFunction(' Fitting_Room ')).toBe('fitting-room')
    expect(functionLabel('jewellery studio')).toBe('Jewellery studio')
    expect(functionLabel(null)).toBe('Unassigned')
    expect(functionIcon('wardrobe')).toBe('👗')
  })

  it('applies saved assignments without changing geometry', () => {
    const [next] = applyRoomAssignments([room], { r1: 'wardrobe', r2: 'kitchen' })
    expect(next.room_function).toBe('wardrobe')
    expect(next.polygon).toEqual(room.polygon)
    expect(next.room_name).toBe('Room A')
  })

  it('leaves unassigned rooms untouched', () => {
    expect(applyRoomAssignments([room], {})[0]).toBe(room)
  })
})
