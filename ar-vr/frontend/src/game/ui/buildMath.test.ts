import { describe, expect, it } from 'vitest'
import {
  addRoom, clampRoom, dominantColoursFromPixels, moveRoom, nextBuildId, removeRoom, resizeRoom,
  roomAtPoint, roomConnections, roomsOverlap, type PlanRoom,
} from './buildMath'

describe('mood-board colour extraction (Pack 6, local-only)', () => {
  it('buckets pixels and returns dominant hex colours first', () => {
    const px = new Uint8ClampedArray([
      255, 0, 0, 255, 254, 10, 10, 255, // reds
      0, 0, 255, 255, // blue
      0, 0, 255, 0, // transparent ignored
    ])
    const colours = dominantColoursFromPixels(px, 5)
    expect(colours[0]).toMatch(/^#f[0-9a-f]{5}$/i)
    expect(colours.length).toBe(2)
  })

  it('returns empty for empty input', () => {
    expect(dominantColoursFromPixels([])).toEqual([])
  })
})

describe('plan geometry', () => {
  const rooms = [
    { id: 'living', x: 0, z: 0, w: 10, d: 4 },
    { id: 'bed', x: 0, z: 4, w: 5, d: 4 },
  ]
  it('finds the containing room', () => {
    expect(roomAtPoint(rooms, 5, 2)).toBe('living')
    expect(roomAtPoint(rooms, 2, 6)).toBe('bed')
    expect(roomAtPoint(rooms, 8, 6)).toBeNull()
  })
})

describe('structural plan editing (BATISSE)', () => {
  const room = (overrides: Partial<PlanRoom> = {}): PlanRoom => ({
    id: 'studio', label: 'Studio', x: 6, z: 4, w: 3, d: 3, function: 'studio', wallColor: '#33524f',
    ...overrides,
  })

  it('clamps rooms inside the plan at a minimum size', () => {
    const clamped = clampRoom(room({ x: 99, z: -4, w: 0.2, d: 99 }))
    expect(clamped.x + clamped.w).toBeLessThanOrEqual(10)
    expect(clamped.z).toBe(0)
    expect(clamped.w).toBe(1.2)
    expect(clamped.d).toBe(8)
  })

  it('resizes and moves without leaving the plan', () => {
    expect(resizeRoom(room(), 5, -9)).toMatchObject({ w: 8, d: 1.2 })
    const moved = moveRoom(room(), 5, 5)
    expect(moved.x + moved.w).toBeLessThanOrEqual(10)
    expect(moved.z + moved.d).toBeLessThanOrEqual(8)
  })

  it('detects overlap but allows shared walls', () => {
    const a = room({ x: 0, z: 0, w: 5, d: 4 })
    expect(roomsOverlap(a, room({ x: 4, z: 0, w: 3, d: 3 }))).toBe(true)
    expect(roomsOverlap(a, room({ x: 5, z: 0, w: 3, d: 3 }))).toBe(false)
  })

  it('adds a room but refuses duplicates and overlaps', () => {
    const base = [room({ id: 'living', x: 0, z: 0, w: 5, d: 4 })]
    expect(addRoom(base, room())).toHaveLength(2)
    expect(addRoom(base, room({ id: 'living' }))).toHaveLength(1)
    expect(addRoom(base, room({ x: 2, z: 1 }))).toHaveLength(1)
  })

  it('finds rooms that share a wall (connections)', () => {
    const rooms = [
      room({ id: 'living', x: 0, z: 0, w: 5, d: 4 }),
      room({ id: 'bed', x: 5, z: 0, w: 5, d: 4 }),
      room({ id: 'bath', x: 0, z: 4, w: 5, d: 2 }),
      room({ id: 'island', x: 6, z: 6, w: 2, d: 1 }),
    ]
    const connections = roomConnections(rooms)
    expect(connections).toEqual(expect.arrayContaining([
      { a: 'living', b: 'bed', axis: 'x', shared: 4 },
      { a: 'living', b: 'bath', axis: 'z', shared: 5 },
    ]))
    // The detached island connects to nothing.
    expect(connections.some(c => c.a === 'island' || c.b === 'island')).toBe(false)
  })

  it('removing a room reassigns its furniture instead of dropping it', () => {
    const rooms = [room({ id: 'living', x: 0, z: 0, w: 10, d: 4 }), room({ id: 'bed', x: 0, z: 4, w: 5, d: 4 })]
    const furniture = [
      { room_id: 'bed', x: 2, z: 6 },
      { room_id: 'living', x: 3, z: 2 },
    ]
    const next = removeRoom(rooms, furniture, 'bed')
    expect(next.rooms.map(r => r.id)).toEqual(['living'])
    expect(next.furniture[0].room_id).toBe('living')
    expect(next.furniture[1].room_id).toBe('living')
    // The last room is protected.
    expect(removeRoom(next.rooms, next.furniture, 'living').rooms).toHaveLength(1)
  })

  it('snaps room edges to the quarter-metre wall grid', () => {
    const snapped = clampRoom(room({ x: 1.13, z: 2.37, w: 3.1, d: 2.62 }))
    expect(snapped.x).toBe(1.25)
    expect(snapped.z).toBe(2.25)
    expect(snapped.w).toBe(3)
    expect(snapped.d).toBe(2.5)
  })

  it('stacked rooms on different floors do not count as overlapping', () => {
    const down = room({ id: 'a', x: 0, z: 0, w: 5, d: 4, floor_id: 'floor-0' })
    const up = room({ id: 'b', x: 0, z: 0, w: 5, d: 4, floor_id: 'floor-1' })
    expect(roomsOverlap(down, up)).toBe(false)
    expect(roomsOverlap(down, room({ id: 'c', x: 0, z: 0, w: 5, d: 4, floor_id: 'floor-0' }))).toBe(true)
  })

  it('gives same-tick furniture and room drafts distinct ids', () => {
    const stamp = 1700000000000
    const ids = Array.from({ length: 6 }, () => nextBuildId('mood-lamp', stamp))
    expect(new Set(ids).size).toBe(ids.length)
    expect(ids.every(id => id.startsWith('mood-lamp-'))).toBe(true)
  })
})
