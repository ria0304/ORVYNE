import { describe, expect, it } from 'vitest'
import batisseDoorGeometry from './__fixtures__/batisse-door-geometry.json'
import {
  PORTAL_COOLDOWN_MS,
  deriveSpatialModel,
  detectPortalCrossing,
  pointInPolygon,
  roomAtPolygon,
  type Portal,
  type SpatialRoom,
} from './portal'

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T

const modelFrom = (geometry: unknown) => {
  const model = deriveSpatialModel(geometry)
  if (!model) throw new Error('expected spatial model')
  return model
}

describe('deriveSpatialModel', () => {
  it('derives a walkable door from a real BATISSE rebuild response', () => {
    const model = modelFrom(batisseDoorGeometry)
    expect(model.rooms).toHaveLength(2)
    expect(model.portals).toHaveLength(1)
    const portal = model.portals[0]
    expect(portal.floorId).toBe('floor-0')
    expect(portal.sourceId).toBe('door-1')
    expect(portal.walkable).toBe(true)
    expect(portal.transitional).toBe(true)
    expect(portal.roomIds).toEqual(['room-a', 'room-b'])
    expect(portal.fromRoomId).toBe('room-b')
    expect(portal.toRoomId).toBe('room-a')
    expect(model.graph['room-a']).toContain('room-b')
    expect(model.graph['room-b']).toContain('room-a')
  })

  it('does not use wall.room_ids ordering to choose crossing direction', () => {
    const geometry = clone(batisseDoorGeometry)
    geometry.floors[0].walls[2].start = [6.0, 0.0]
    geometry.floors[0].walls[2].end = [0.0, 0.0]
    geometry.floors[0].walls[2].room_ids = ['room-b', 'room-a']
    const portal = modelFrom(geometry).portals[0]
    expect(portal.roomIds).toEqual(['room-b', 'room-a'])
    expect(portal.fromRoomId).toBe('room-a')
    expect(portal.toRoomId).toBe('room-b')
  })

  it('rejects a door whose opening is too narrow for the player and wall thickness', () => {
    const geometry = clone(batisseDoorGeometry)
    geometry.floors[0].wall_thickness = 0.35
    for (const wall of geometry.floors[0].walls) wall.thickness = 0.35
    const model = modelFrom(geometry)
    expect(model.portals[0].walkable).toBe(false)
    expect(model.portals[0].transitional).toBe(false)
    expect(model.graph).toEqual({})
  })

  it('rejects windows with a raised sill', () => {
    const geometry = clone(batisseDoorGeometry)
    geometry.floors[0].openings[0].type = 'window'
    geometry.floors[0].openings[0].sill_height = 0.9
    const portal = modelFrom(geometry).portals[0]
    expect(portal.walkable).toBe(false)
    expect(portal.transitional).toBe(false)
  })

  it('does not treat needs_review as a walkability gate', () => {
    const geometry = clone(batisseDoorGeometry)
    geometry.floors[0].openings[0].needs_review = true
    const portal = modelFrom(geometry).portals[0]
    expect(portal.needsReview).toBe(true)
    expect(portal.walkable).toBe(true)
  })

  it('leaves a physical gap in wall colliders at the door', () => {
    const model = modelFrom(batisseDoorGeometry)
    const wallZ = model.colliders.filter(c => Math.abs(c.az) < 1e-6 && Math.abs(c.bz) < 1e-6)
    expect(wallZ).toHaveLength(2)
    const gapStart = Math.max(...wallZ.filter(c => c.bx <= 3).map(c => c.bx))
    const gapEnd = Math.min(...wallZ.filter(c => c.ax >= 3).map(c => c.ax))
    expect(gapStart).toBeCloseTo(2.55, 5)
    expect(gapEnd).toBeCloseTo(3.45, 5)
    expect(gapEnd - gapStart).toBeGreaterThan(0.75)
  })
})

describe('pointInPolygon and roomAtPolygon', () => {
  const rooms: SpatialRoom[] = [
    { room_id: 'room-a', polygon: [[0, 0], [6, 0], [6, 4], [0, 4]], center: { x: 3, z: 2 }, width: 6, depth: 4, floorId: 'floor-0', elevation: 0 },
    { room_id: 'room-b', polygon: [[0, -4], [6, -4], [6, 0], [0, 0]], center: { x: 3, z: -2 }, width: 6, depth: 4, floorId: 'floor-0', elevation: 0 },
  ]

  it('detects interior and boundary points', () => {
    expect(pointInPolygon(3, 2, rooms[0].polygon!)).toBe(true)
    expect(pointInPolygon(3, -2, rooms[0].polygon!)).toBe(false)
    expect(pointInPolygon(3, 0, rooms[0].polygon!)).toBe(true)
  })

  it('uses the previous room when a point lies on a shared boundary', () => {
    expect(roomAtPolygon(rooms, 3, 0)?.room_id).toBe('room-a')
    expect(roomAtPolygon(rooms, 3, 0, 'room-b')?.room_id).toBe('room-b')
    expect(roomAtPolygon(rooms, 3, -2, 'room-a')?.room_id).toBe('room-b')
  })
})

describe('detectPortalCrossing', () => {
  const portal: Portal = modelFrom(batisseDoorGeometry).portals[0]

  it('reports the geometrically derived room when the player crosses the portal', () => {
    const previous = new Map([[portal.id, -0.12]])
    expect(detectPortalCrossing({ x: 3, z: 0.12 }, [portal], previous)?.enteredRoomId).toBe('room-a')
  })

  it('reports the other room on a legitimate return crossing', () => {
    const previous = new Map([[portal.id, 0.12]])
    const last = new Map([[portal.id, Date.now() - PORTAL_COOLDOWN_MS - 1]])
    expect(detectPortalCrossing({ x: 3, z: -0.12 }, [portal], previous, Date.now(), last)?.enteredRoomId).toBe('room-b')
  })

  it('ignores jitter, lateral movement away from the opening, and cooldown violations', () => {
    expect(detectPortalCrossing({ x: 3, z: 0.02 }, [portal], new Map([[portal.id, -0.02]]))).toBeNull()
    expect(detectPortalCrossing({ x: 0.1, z: 0.12 }, [portal], new Map([[portal.id, -0.12]]))).toBeNull()
    const now = Date.now()
    expect(detectPortalCrossing({ x: 3, z: -0.12 }, [portal], new Map([[portal.id, 0.12]]), now, new Map([[portal.id, now - 10]]))).toBeNull()
  })
})
