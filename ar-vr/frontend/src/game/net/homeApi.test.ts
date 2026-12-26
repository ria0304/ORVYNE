import { describe, expect, it } from 'vitest'
import { extractRooms } from './homeApi'

/** BATISSE FloorPlanGeometry as returned by the gateway upload endpoint. */
const geometry = {
  version: 1,
  units: 'm',
  floors: [
    {
      id: 'floor-1',
      rooms: [
        { id: 'room-a', name: 'Room A', polygon: [[0, 0], [6, 0], [6, 4], [0, 4]], width: 6, depth: 4 },
        { id: 'room-b', name: 'Kitchen', polygon: [[6, 0], [10, 0], [10, 4], [6, 4]], width: 4, depth: 4 },
      ],
    },
  ],
}

describe('extractRooms', () => {
  it('extracts rooms from a BATISSE geometry nested under floors', () => {
    const rooms = extractRooms({ geometry })
    expect(rooms).toHaveLength(2)
    expect(rooms[0].label).toBe('Room A')
    expect(rooms[1].label).toBe('Kitchen')
    // Normalised onto the 10x8 plan.
    expect(rooms[0].x).toBe(0)
    expect(rooms[0].w).toBe(6)
    expect(rooms[1].x).toBe(6)
    expect(rooms[1].w).toBe(4)
  })

  it('extracts rooms from a bare floors payload', () => {
    const rooms = extractRooms(geometry)
    expect(rooms.map(room => room.label)).toEqual(['Room A', 'Kitchen'])
  })

  it('returns [] when the payload carries no rooms', () => {
    expect(extractRooms({ success: true, room_count: 0 })).toEqual([])
    expect(extractRooms(null)).toEqual([])
    expect(extractRooms({ geometry: { floors: [] } })).toEqual([])
  })
})
