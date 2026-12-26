import { describe, expect, it } from 'vitest'
import { createFurniture } from './furniture'
import {
  collectionSummaryText, normalizeCollectionPayload, normalizeCollectionSummary, snapshotCollection,
} from './collections'

describe('personal collections', () => {
  it('snapshots only user-placed furniture and trims slot limits', () => {
    const userLamp = createFurniture('lamp', [1, 0.75, 2], 'room-a', 'user-lamp')
    const generatedSofa = createFurniture('sofa', [0, 0.5, 0], 'room-a', 'furn-1')
    const snapshot = snapshotCollection({
      furniture: [userLamp, generatedSofa],
      slots: Array(12).fill(null),
      storage: Array(30).fill(null),
      roomAssignments: { 'room-a': 'wardrobe' },
      visitedRooms: ['room-a', 'room-a'],
      weather: 'rain',
      savedAt: '2026-01-01T00:00:00.000Z',
    })
    expect(snapshot.slots).toHaveLength(9)
    expect(snapshot.storage).toHaveLength(24)
    expect(snapshot.furniture.map(item => item.furniture_id)).toEqual(['user-lamp'])
    expect(snapshot.room_assignments).toEqual({ 'room-a': 'wardrobe' })
    expect(snapshot.visited_rooms).toEqual(['room-a', 'room-a'])
    expect(snapshot.saved_at).toBe('2026-01-01T00:00:00.000Z')
  })

  it('normalizes untrusted summaries and payloads', () => {
    expect(normalizeCollectionSummary({ collection_id: ' c1 ', name: 'Nook', item_count: 2 })).toEqual({
      collection_id: 'c1', name: 'Nook', kind: 'room-layout', updated_at: null, item_count: 2, room_count: 0,
    })
    expect(normalizeCollectionSummary({ name: 'No id' })).toBeNull()
    const payload = normalizeCollectionPayload({
      slots: [null],
      storage: [{ id: 'lamp', quantity: 2 }],
      furniture: [
        { furniture_id: 'user-1', furniture_type: 'lamp', position_x: 1, position_y: 2, position_z: 3 },
        { furniture_id: '', furniture_type: 'lamp' },
      ],
      room_assignments: { ' r1 ': 'kitchen', r2: 5 },
      visited_rooms: ['r1', '', 7],
      weather: 'snow',
    })
    expect(payload?.furniture).toHaveLength(1)
    expect(payload?.furniture[0]).toMatchObject({ furniture_id: 'user-1', position_x: 1, position_z: 3 })
    expect(payload?.room_assignments).toEqual({ r1: 'kitchen' })
    expect(payload?.visited_rooms).toEqual(['r1'])
    expect(payload?.weather).toBe('clear')
    expect(payload?.storage).toHaveLength(1)
  })

  it('formats readable collection summaries', () => {
    expect(collectionSummaryText({
      collection_id: 'c1', name: 'Nook', kind: 'room-layout', updated_at: null, item_count: 1, room_count: 2,
    })).toBe('1 object · 2 assigned rooms')
  })
})
