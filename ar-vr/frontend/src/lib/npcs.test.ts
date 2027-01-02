import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { createNpcLayer, isShopStaff, nearestNpc, npcLodTier, resolveNpcSpawn, resolveShopBehaviour, worldHourFromElapsed, type NpcPresence } from './npcs'
import type { WallCollider } from './collision'
import { pointInPolygon, type Portal, type SpatialRoom } from './portal'

const presence = (
  npcId: string,
  color: string,
  target: [number, number, number] = [0, 0, -2],
  roomId = 'hall',
): NpcPresence => ({
  npc_id: npcId,
  name: npcId,
  role: 'guide',
  color,
  room_id: roomId,
  activity: 'waiting',
  dialogue: 'Hello',
  enabled: true,
  target,
})

describe('nearestNpc', () => {
  it('returns the nearest enabled NPC within range', () => {
    const presences: NpcPresence[] = [
      { npc_id: 'a', name: 'A', role: 'r', color: '#fff', room_id: 'living', activity: 'idle', dialogue: 'hi', enabled: true, target: [0,0,0] },
      { npc_id: 'b', name: 'B', role: 'r', color: '#fff', room_id: 'living', activity: 'idle', dialogue: 'hi', enabled: true, target: [1,0,0] },
      { npc_id: 'c', name: 'C', role: 'r', color: '#fff', room_id: 'living', activity: 'idle', dialogue: 'hi', enabled: false, target: [0.2,0,0] },
    ]
    expect(nearestNpc({x:0.9,z:0}, presences, 2)?.npc_id).toBe('b')
    expect(nearestNpc({x:0.1,z:0}, presences, 0.15)?.npc_id).toBe('a')
    expect(nearestNpc({x:10,z:10}, presences, 2)).toBeNull()
  })
})

describe('createNpcLayer', () => {
  it('reconciles changes without replacing existing inhabitant meshes', () => {
    const layer = createNpcLayer([presence('npc-a', '#22c55e')])
    const first = layer.group.getObjectByName('npc-npc-a') as THREE.Group
    const start = first.position.clone()
    expect(first).toBeInstanceOf(THREE.Group)

    layer.updatePresences([presence('npc-a', '#ef4444'), presence('npc-b', '#3b82f6')])

    expect(layer.group.getObjectByName('npc-npc-a')).toBe(first)
    expect(first.position.equals(start)).toBe(true)
    expect(layer.group.getObjectByName('npc-npc-b')).toBeInstanceOf(THREE.Group)

    layer.updatePresences([])
    expect(layer.group.getObjectByName('npc-npc-a')).toBeUndefined()
    expect(layer.group.getObjectByName('npc-npc-b')).toBeUndefined()
  })

  it('keeps NPC targets out of solid walls', () => {
    const layer = createNpcLayer([presence('npc-wall', '#22c55e', [0, 0, 0])], [
      { ax: -1, az: 0, bx: 1, bz: 0, r: 0.1 },
    ])
    const npc = layer.group.getObjectByName('npc-npc-wall') as THREE.Group
    expect(npc.position.z).toBeCloseTo(0.35, 2)
  })

  it('keeps scheduled targets inside the matching room polygon', () => {
    const room: SpatialRoom = {
      room_id: 'garden', polygon: [[-2, -2], [2, -2], [2, 2], [-2, 2]],
      center: { x: 10, z: 10 }, width: 4, depth: 4, floorId: 'ground', elevation: 0,
    }
    const spawn = resolveNpcSpawn(presence('npc-room', '#22c55e', [9, 0, 9], 'garden'), { rooms: [room] })
    expect(spawn.x).toBeCloseTo(10, 2)
    expect(spawn.z).toBeCloseTo(10, 2)
  })

  it('moves targets away from walkable door openings', () => {
    const room: SpatialRoom = {
      room_id: 'hall', polygon: [[-3, -3], [3, -3], [3, 3], [-3, 3]],
      center: { x: 0, z: 0 }, width: 6, depth: 6, floorId: 'ground', elevation: 0,
    }
    const portal: Portal = {
      id: 'door', sourceId: 'wall', floorId: 'ground', elevation: 0, kind: 'door',
      center: { x: 0, z: 0 }, tangent: { x: 1, z: 0 }, normal: { x: 0, z: 1 },
      width: 1, halfWidth: 0.5, thickness: 0.1, sill: 0, top: 2,
      walkable: true, transitional: false, roomIds: ['hall'], needsReview: false,
    }
    const spawn = resolveNpcSpawn(presence('npc-door', '#22c55e', [0, 0, 0]), { rooms: [room], portals: [portal] })
    expect(Math.abs(spawn.z)).toBeGreaterThan(0.4)
  })

  it('keeps its valid position and reports an unreachable room instead of teleporting', () => {
    const first: SpatialRoom = {
      room_id: 'first', polygon: [[-2, -2], [2, -2], [2, 2], [-2, 2]],
      center: { x: 0, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0,
    }
    const second: SpatialRoom = {
      room_id: 'second', polygon: [[8, -2], [12, -2], [12, 2], [8, 2]],
      center: { x: 10, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0,
    }
    const layer = createNpcLayer([presence('npc-travel', '#22c55e', [0, 0, 0], 'first')], [], [first])
    const npc = layer.group.getObjectByName('npc-npc-travel') as THREE.Group
    expect(npc.position.x).toBeCloseTo(0, 2)
    layer.updatePresences([presence('npc-travel', '#22c55e', [10, 0, 0], 'second')], [], [first, second])
    layer.update(0.1, 0)
    expect(npc.position.x).toBeCloseTo(0, 2)
    expect(layer.navigationState('npc-travel')).toBe('unreachable')
  })

  it('plans a multi-waypoint path through a connecting doorway portal', async () => {
    const { planDoorwayPath } = await import('./npcs')
    const roomA: SpatialRoom = {
      room_id: 'a', polygon: [[-4, -2], [0, -2], [0, 2], [-4, 2]],
      center: { x: -2, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0,
    }
    const roomB: SpatialRoom = {
      room_id: 'b', polygon: [[0, -2], [4, -2], [4, 2], [0, 2]],
      center: { x: 2, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0,
    }
    const door: Portal = {
      id: 'd1', sourceId: 'w1', floorId: 'ground', elevation: 0, kind: 'door',
      center: { x: 0, z: 0 }, tangent: { x: 0, z: 1 }, normal: { x: 1, z: 0 },
      width: 1, halfWidth: 0.5, thickness: 0.1, sill: 0, top: 2,
      walkable: true, transitional: true, fromRoomId: 'a', toRoomId: 'b', roomIds: ['a', 'b'], needsReview: false,
    }
    const path = planDoorwayPath({ x: -2, z: 0 }, new THREE.Vector3(2, 0, 0), [roomA, roomB], [door])
    expect(path.length).toBeGreaterThan(1)
    expect(path.some(pt => Math.abs(pt.x) < 0.01 && Math.abs(pt.z) < 0.01)).toBe(true)
    expect(path[path.length - 1].x).toBeCloseTo(2, 2)
  })

  it('rejects missing endpoints, disconnected rooms, and closed portals', async () => {
    const { planDoorwayPath } = await import('./npcs')
    const a: SpatialRoom = { room_id: 'a', polygon: [[-3,-2],[0,-2],[0,2],[-3,2]], center: { x: -1.5, z: 0 }, width: 3, depth: 4, floorId: 'ground', elevation: 0 }
    const b: SpatialRoom = { room_id: 'b', polygon: [[0,-2],[3,-2],[3,2],[0,2]], center: { x: 1.5, z: 0 }, width: 3, depth: 4, floorId: 'ground', elevation: 0 }
    const door: Portal = { id: 'd', sourceId: 'd', floorId: 'ground', elevation: 0, kind: 'door', center: { x: 0, z: 0 }, tangent: { x: 0, z: 1 }, normal: { x: 1, z: 0 }, width: 1, halfWidth: 0.5, thickness: 0.1, sill: 0, top: 2, walkable: true, transitional: true, fromRoomId: 'a', toRoomId: 'b', roomIds: ['a', 'b'], needsReview: false }
    const start = { x: -1, z: 0 }, goal = new THREE.Vector3(1, 0, 0)
    expect(planDoorwayPath(start, goal, [a, b], [], 'a', 'b')).toEqual([])
    expect(planDoorwayPath(start, goal, [a, b], [door], 'missing', 'b')).toEqual([])
    expect(planDoorwayPath(start, goal, [a, b], [door], 'a', 'b', { 'a:b': false })).toEqual([])
    expect(planDoorwayPath(start, goal, [a, b], [door], 'a', 'b').length).toBeGreaterThan(1)
  })

  it('walks through an open doorway and remains in place when the door is closed', () => {
    const a: SpatialRoom = { room_id: 'a', polygon: [[-4,-2],[0,-2],[0,2],[-4,2]], center: { x: -2, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0 }
    const b: SpatialRoom = { room_id: 'b', polygon: [[0,-2],[4,-2],[4,2],[0,2]], center: { x: 2, z: 0 }, width: 4, depth: 4, floorId: 'ground', elevation: 0 }
    const door: Portal = { id: 'door', sourceId: 'door', floorId: 'ground', elevation: 0, kind: 'door', center: { x: 0, z: 0 }, tangent: { x: 0, z: 1 }, normal: { x: 1, z: 0 }, width: 1, halfWidth: 0.5, thickness: 0.1, sill: 0, top: 2, walkable: true, transitional: true, fromRoomId: 'a', toRoomId: 'b', roomIds: ['a', 'b'], needsReview: false }
    const layer = createNpcLayer([presence('walker', '#22c55e', [0, 0, 0], 'a')], [], [a, b], [door])
    const npc = layer.group.getObjectByName('npc-walker') as THREE.Group
    const destination = presence('walker', '#22c55e', [0, 0, 0], 'b')
    layer.updatePresences([destination], [], [a, b], [door], { 'a:b': false })
    for (let i = 0; i < 100; i++) layer.update(0.1, i / 10)
    expect(npc.position.x).toBeCloseTo(-2, 1)
    expect(layer.navigationState('walker')).toBe('unreachable')
    expect(layer.currentRoomId('walker')).toBe('a')

    layer.updatePresences([destination], [], [a, b], [door], { 'a:b': true })
    let physicallyCrossed = false
    for (let i = 0; i < 120; i++) {
      const priorX = npc.position.x
      layer.update(0.1, i / 10)
      if (priorX < door.center.x && npc.position.x >= door.center.x) physicallyCrossed = true
    }
    expect(npc.position.x).toBeGreaterThan(1.8)
    expect(physicallyCrossed).toBe(true)
    expect(layer.currentRoomId('walker')).toBe('b')
    expect(layer.navigationState('walker')).toBe('idle')
  })

  it('stays blocked by a solid obstacle and resumes when the collision topology changes', () => {
    const room: SpatialRoom = { room_id: 'r', polygon: [[-3,-3],[3,-3],[3,3],[-3,3]], center: { x: 0, z: 0 }, width: 6, depth: 6, floorId: 'ground', elevation: 0 }
    const wall = { ax: -1, az: 0, bx: 1, bz: 0, r: 0.1 }
    const start = presence('obstacle-walker', '#22c55e', [0, 0, -1], 'r')
    const goal = presence('obstacle-walker', '#22c55e', [0, 0, 1], 'r')
    const layer = createNpcLayer([start], [wall], [room])
    const npc = layer.group.getObjectByName('npc-obstacle-walker') as THREE.Group
    layer.updatePresences([goal], [wall], [room], [])
    for (let i = 0; i < 30; i++) layer.update(0.1, i / 10)
    expect(layer.navigationState('obstacle-walker')).toBe('blocked')
    expect(npc.position.z).toBeLessThan(0)
    layer.updatePresences([goal], [], [room], [])
    for (let i = 0; i < 40; i++) layer.update(0.1, i / 10)
    expect(npc.position.z).toBeGreaterThan(0.8)
    expect(layer.navigationState('obstacle-walker')).toBe('idle')
  })

  it('settles at the final waypoint when the player is standing on it', () => {
    const room: SpatialRoom = { room_id: 'r', polygon: [[-3,-3],[3,-3],[3,3],[-3,3]], center: { x: 0, z: 0 }, width: 6, depth: 6, floorId: 'ground', elevation: 0 }
    const start = presence('player-walker', '#22c55e', [-2, 0, 0], 'r')
    const goal = presence('player-walker', '#22c55e', [0, 0, 0], 'r')
    const layer = createNpcLayer([start], [], [room])
    const npc = layer.group.getObjectByName('npc-player-walker') as THREE.Group
    layer.updatePresences([goal], [], [room], [])
    // The player stands exactly on the room centre, which is the NPC's target.
    const player = [{ ax: 0, az: 0, bx: 0, bz: 0, r: 0.3 }]
    for (let i = 0; i < 120; i++) layer.update(0.1, i / 10, player)
    expect(layer.navigationState('player-walker')).toBe('idle')
    expect(layer.currentRoomId('player-walker')).toBe('r')
    expect(Math.hypot(npc.position.x, npc.position.z)).toBeGreaterThanOrEqual(0.5)
    layer.dispose()
  })

  it('routes around tagged furniture without crossing its collision boundary', () => {
    const room: SpatialRoom = { room_id: 'r', polygon: [[-3,-3],[3,-3],[3,3],[-3,3]], center: { x: 0, z: 0 }, width: 6, depth: 6, floorId: 'ground', elevation: 0 }
    const furniture: WallCollider[] = [
      { ax: -0.35, az: -0.45, bx: 0.35, bz: -0.45, r: 0.05, kind: 'furniture', furnitureId: 'table' },
      { ax: 0.35, az: -0.45, bx: 0.35, bz: 0.45, r: 0.05, kind: 'furniture', furnitureId: 'table' },
      { ax: 0.35, az: 0.45, bx: -0.35, bz: 0.45, r: 0.05, kind: 'furniture', furnitureId: 'table' },
      { ax: -0.35, az: 0.45, bx: -0.35, bz: -0.45, r: 0.05, kind: 'furniture', furnitureId: 'table' },
    ]
    const start = presence('furniture-walker', '#22c55e', [-1, 0, 0], 'r')
    const goal = presence('furniture-walker', '#22c55e', [1, 0, 0], 'r')
    const layer = createNpcLayer([start], furniture, [room])
    const npc = layer.group.getObjectByName('npc-furniture-walker') as THREE.Group
    layer.updatePresences([goal], furniture, [room], [])
    let crossedFurniture = false
    for (let i = 0; i < 400 && layer.navigationState('furniture-walker') !== 'idle'; i++) {
      layer.update(0.1, i / 10)
      if (Math.abs(npc.position.x) < 0.4 && Math.abs(npc.position.z) < 0.5) crossedFurniture = true
    }
    expect(layer.navigationState('furniture-walker')).toBe('idle')
    expect(crossedFurniture).toBe(false)
    expect(npc.position.x).toBeCloseTo(1, 1)
    layer.dispose()
  })

  it('separates two NPCs that meet on a narrow route and lets both continue', () => {
    const room: SpatialRoom = { room_id: 'r', polygon: [[-4,-3],[4,-3],[4,3],[-4,3]], center: { x: 0, z: 0 }, width: 8, depth: 6, floorId: 'ground', elevation: 0 }
    const left = presence('walker-a', '#22c55e', [-1.5, 0, 0], 'r')
    const right = presence('walker-b', '#3b82f6', [1.5, 0, 0], 'r')
    const layer = createNpcLayer([left, right], [], [room])
    const a = layer.group.getObjectByName('npc-walker-a') as THREE.Group
    const b = layer.group.getObjectByName('npc-walker-b') as THREE.Group
    layer.updatePresences([
      { ...left, target: [1.5, 0, 0] },
      { ...right, target: [-1.5, 0, 0] },
    ], [], [room], [])
    let closest = Infinity
    for (let i = 0; i < 500; i++) {
      layer.update(0.1, i / 10)
      closest = Math.min(closest, Math.hypot(a.position.x - b.position.x, a.position.z - b.position.z))
    }
    expect(closest).toBeGreaterThanOrEqual(0.49)
    expect(layer.navigationState('walker-a')).toBe('idle')
    expect(layer.navigationState('walker-b')).toBe('idle')
    expect(Math.hypot(a.position.x - 1.5, a.position.z)).toBeLessThan(0.13)
    expect(Math.hypot(b.position.x + 1.5, b.position.z)).toBeLessThan(0.13)
    layer.dispose()
  })

  it('assigns safe initial positions when multiple NPCs share a scheduled room spawn', () => {
    const room: SpatialRoom = { room_id: 'r', polygon: [[-3,-3],[3,-3],[3,3],[-3,3]], center: { x: 0, z: 0 }, width: 6, depth: 6, floorId: 'ground', elevation: 0 }
    const layer = createNpcLayer([
      presence('spawn-a', '#22c55e', [0, 0, 0], 'r'),
      presence('spawn-b', '#3b82f6', [0, 0, 0], 'r'),
      presence('spawn-c', '#f97316', [0, 0, 0], 'r'),
    ], [], [room])
    const positions = ['spawn-a', 'spawn-b', 'spawn-c'].map(id => (layer.group.getObjectByName(`npc-${id}`) as THREE.Group).position)
    for (let i = 0; i < positions.length; i++) for (let j = i + 1; j < positions.length; j++) {
      expect(Math.hypot(positions[i].x - positions[j].x, positions[i].z - positions[j].z)).toBeGreaterThanOrEqual(0.55)
    }
    expect(positions.every(position => pointInPolygon(position.x, position.z, room.polygon))).toBe(true)
    layer.dispose()
  })
})

describe('shop routines', () => {
  it('derives the world hour from simulation elapsed time', () => {
    expect(worldHourFromElapsed(0)).toBe(0)
    expect(worldHourFromElapsed(60)).toBe(12)
    expect(worldHourFromElapsed(120)).toBe(0)
    expect(worldHourFromElapsed(Number.NaN)).toBe(0)
    expect(worldHourFromElapsed(-5)).toBe(0)
  })

  it('recognises staff from either role field', () => {
    expect(isShopStaff({ role: 'Shopkeeper', shop_role: 'shopkeeper' })).toBe(true)
    expect(isShopStaff({ role: 'Staff', shop_role: 'cashier' })).toBe(true)
    expect(isShopStaff({ role: 'Resident', shop_role: 'stocker' })).toBe(true)
    expect(isShopStaff({ role: 'Shopper', shop_role: 'browser' })).toBe(false)
    expect(isShopStaff({ role: 'guide' })).toBe(false)
  })

  it('recognises the gateway catalogue roles (shop_keeper, shop_assistant, barista)', () => {
    // These are the exact role strings in the backend NPC catalogue.
    expect(isShopStaff({ role: 'shop_keeper', shop_role: 'shopkeeper' })).toBe(true)
    expect(isShopStaff({ role: 'shop_keeper' })).toBe(true)
    expect(isShopStaff({ role: 'shop_assistant', shop_role: 'shop_assistant' })).toBe(true)
    expect(isShopStaff({ role: 'shop_assistant' })).toBe(true)
    expect(isShopStaff({ role: 'barista', shop_role: 'barista' })).toBe(true)
    expect(isShopStaff({ role: 'visitor', shop_role: 'shopper' })).toBe(false)
    expect(isShopStaff({ role: 'gardener' })).toBe(false)
  })

  it('cycles staff through serve, restock, break and idle while open', () => {
    expect(resolveShopBehaviour({ isStaff: true, isOpen: true, phase: 0.1 }).task).toBe('working')
    expect(resolveShopBehaviour({ isStaff: true, isOpen: true, phase: 0.35 }).task).toBe('restocking')
    expect(resolveShopBehaviour({ isStaff: true, isOpen: true, phase: 0.6 }).task).toBe('on_break')
    expect(resolveShopBehaviour({ isStaff: true, isOpen: true, phase: 0.9 }).task).toBe('idle')
  })

  it('keeps shoppers browsing and idles everyone when closed', () => {
    expect(resolveShopBehaviour({ isStaff: false, isOpen: true, phase: 0.1 }).task).toBe('browsing')
    const closed = resolveShopBehaviour({ isStaff: true, isOpen: false, phase: 0.1 })
    expect(closed.task).toBe('idle')
    expect(closed.dialogue).toContain('closed')
  })
})

describe('npc level of detail', () => {
  it('uses full detail nearby, reduced in the middle distance and hides far NPCs', () => {
    expect(npcLodTier(5)).toBe('full')
    expect(npcLodTier(35)).toBe('full')
    expect(npcLodTier(36)).toBe('reduced')
    expect(npcLodTier(80)).toBe('reduced')
    expect(npcLodTier(81)).toBe('hidden')
    expect(npcLodTier(Number.POSITIVE_INFINITY)).toBe('hidden')
  })
})
