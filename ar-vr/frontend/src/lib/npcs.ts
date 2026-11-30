import * as THREE from 'three'
import { resolveCollisions, type WallCollider } from './collision'
import { pointInPolygon, roomAtPolygon, type Portal, type SpatialRoom } from './portal'
import { planDistrictPath, type DistrictNavigation, type VenueId } from './district'

export interface NpcDialogueEntry {
  reply: string
  activity?: string
  hour?: number
  at?: string
}

export interface NpcPresence {
  npc_id: string
  name: string
  role: string
  color: string
  room_id: string
  activity: string
  dialogue: string
  enabled: boolean
  target: [number, number, number]
  history?: NpcDialogueEntry[]
  destination_id?: VenueId
}

export interface NpcSpawnContext {
  rooms?: readonly SpatialRoom[]
  portals?: readonly Portal[]
  colliders?: readonly WallCollider[]
  doorStates?: Readonly<Record<string, boolean>>
  district?: DistrictNavigation
}

export type NpcNavigationState = 'moving' | 'idle' | 'blocked' | 'unreachable'
export interface NpcNavigationSnapshot {
  npcId: string
  state: NpcNavigationState
  locationId: string
  destinationId: string
  position: [number, number, number]
}

export interface NpcLayer {
  group: THREE.Group
  update(dt: number, elapsed: number): void
  updatePresences(
    presences: readonly NpcPresence[],
    colliders?: readonly WallCollider[],
    rooms?: readonly SpatialRoom[],
    portals?: readonly Portal[],
    doorStates?: Readonly<Record<string, boolean>>,
    district?: DistrictNavigation,
  ): void
  navigationState(npcId: string): NpcNavigationState | null
  currentRoomId(npcId: string): string | null
  snapshots(): NpcNavigationSnapshot[]
  dispose(): void
}

interface NpcEntry {
  presence: NpcPresence
  target: THREE.Vector3
  waypoints: THREE.Vector3[]
  mesh: THREE.Group
  phase: number
  outfitMaterial: THREE.MeshStandardMaterial
  badgeMaterial: THREE.MeshStandardMaterial
  currentRoomId: string
  pendingRoomId?: string
  pendingExit?: { x: number; z: number }
  navigationState: NpcNavigationState
  destinationId: string
}

const NPC_RADIUS = 0.25

function sameColliders(a: readonly WallCollider[] | undefined, b: readonly WallCollider[] | undefined) {
  if (a === b) return true
  if (!a || !b || a.length !== b.length) return false
  for (let i = 0; i < a.length; i++) {
    const left = a[i], right = b[i]
    if (left.ax !== right.ax || left.az !== right.az || left.bx !== right.bx || left.bz !== right.bz || left.r !== right.r) return false
  }
  return true
}

/** Plan a doorway-aware path across rooms using walkable portals. */
function planRoomDoorwayPath(
  start: { x: number; z: number },
  goal: THREE.Vector3,
  rooms: readonly SpatialRoom[],
  portals: readonly Portal[],
  startRoomId?: string,
  goalRoomId?: string,
  doorStates: Readonly<Record<string, boolean>> = {},
): THREE.Vector3[] {
  const roomIds = new Set(rooms.map(room => room.room_id))
  if (startRoomId && !roomIds.has(startRoomId)) return []
  if (goalRoomId && !roomIds.has(goalRoomId)) return []
  const startRoom = roomAtPolygon(rooms, start.x, start.z, startRoomId)
  const source = startRoom?.room_id ?? (startRoomId && roomIds.has(startRoomId) ? startRoomId : undefined)
  const destination = goalRoomId && roomIds.has(goalRoomId)
    ? goalRoomId
    : roomAtPolygon(rooms, goal.x, goal.z)?.room_id
  if (!source || !destination) return []
  if (source === destination) return [goal.clone()]
  const roomById = new Map(rooms.map(room => [room.room_id, room]))
  const adjacency = new Map<string, Array<{ roomId: string; portal: Portal }>>()
  for (const portal of portals) {
    if (!portal.walkable || !portal.transitional || !portal.fromRoomId || !portal.toRoomId) continue
    const a = roomById.get(portal.fromRoomId), b = roomById.get(portal.toRoomId)
    if (!a || !b || a.floorId !== b.floorId || Math.abs(a.elevation - b.elevation) > 0.05) continue
    if (portal.halfWidth <= NPC_RADIUS + portal.thickness / 2) continue
    if (doorStates[`${portal.fromRoomId}:${portal.toRoomId}`] === false
      || doorStates[`${portal.toRoomId}:${portal.fromRoomId}`] === false
      || doorStates[portal.fromRoomId] === false || doorStates[portal.toRoomId] === false) continue
    const link = (from: string, to: string) => {
      const list = adjacency.get(from) ?? []
      list.push({ roomId: to, portal })
      adjacency.set(from, list)
    }
    link(portal.fromRoomId, portal.toRoomId)
    link(portal.toRoomId, portal.fromRoomId)
  }
  const queue = [source]
  const previous = new Map<string, { roomId: string; portal: Portal }>()
  const visited = new Set([source])
  for (let index = 0; index < queue.length && !visited.has(destination); index++) {
    const current = queue[index]
    for (const edge of adjacency.get(current) ?? []) {
      if (visited.has(edge.roomId)) continue
      visited.add(edge.roomId)
      previous.set(edge.roomId, { roomId: current, portal: edge.portal })
      queue.push(edge.roomId)
    }
  }
  if (!visited.has(destination)) return []
  const chain: Array<{ from: string; to: string; portal: Portal }> = []
  for (let room = destination; room !== source;) {
    const edge = previous.get(room)
    if (!edge || chain.length > rooms.length) return []
    chain.push({ from: edge.roomId, to: room, portal: edge.portal })
    room = edge.roomId
  }
  chain.reverse()
  const path: THREE.Vector3[] = []
  for (const { from, to, portal } of chain) {
    const fromRoom = roomById.get(from)!
    const sign = (from === portal.fromRoomId ? 1 : -1)
    const nx = portal.normal.x * sign, nz = portal.normal.z * sign
    const inset = Math.max(portal.thickness / 2 + NPC_RADIUS + 0.04, 0.22)
    path.push(new THREE.Vector3(portal.center.x - nx * inset, fromRoom.elevation, portal.center.z - nz * inset))
    path.push(new THREE.Vector3(portal.center.x, portal.elevation, portal.center.z))
    const toRoom = roomById.get(to)!
    path.push(new THREE.Vector3(portal.center.x + nx * inset, toRoom.elevation, portal.center.z + nz * inset))
  }
  path.push(goal.clone())
  return path
}

export function planDoorwayPath(
  start: { x: number; z: number },
  goal: THREE.Vector3,
  rooms: readonly SpatialRoom[],
  portals: readonly Portal[],
  startNodeId?: string,
  goalNodeId?: string,
  doorStates: Readonly<Record<string, boolean>> = {},
  district?: DistrictNavigation,
): THREE.Vector3[] {
  const districtIds = new Set(district?.nodes.map(node => node.id) ?? [])
  const externalExit = portals.find(portal => portal.walkable && portal.transitional
    && portal.externalNodeId === district?.entryId && portal.fromRoomId && portal.externalSide
    && doorStates[portal.fromRoomId] !== false
    && doorStates[`${portal.fromRoomId}:${portal.externalNodeId}`] !== false)
  const exitRoomId = externalExit?.fromRoomId
  const exitInset = externalExit ? externalExit.thickness / 2 + NPC_RADIUS + 0.07 : 0
  const pointOnSide = (side: -1 | 1) => new THREE.Vector3(
    externalExit!.center.x + externalExit!.normal.x * side * exitInset,
    externalExit!.elevation,
    externalExit!.center.z + externalExit!.normal.z * side * exitInset,
  )
  if (goalNodeId && districtIds.has(goalNodeId)) {
    if (startNodeId && districtIds.has(startNodeId)) return planDistrictPath(start, goalNodeId, district!)
    if (!externalExit || !exitRoomId || !district) return []
    const inside = pointOnSide(externalExit.externalSide === 1 ? -1 : 1)
    const outside = pointOnSide(externalExit.externalSide!)
    const homePath = planRoomDoorwayPath(start, inside, rooms, portals, startNodeId, exitRoomId, doorStates)
    if (!homePath.length) return []
    const districtPath = planDistrictPath(outside, goalNodeId, district)
    if (!districtPath.length) return []
    return [...homePath, new THREE.Vector3(externalExit.center.x, externalExit.elevation, externalExit.center.z), outside, ...districtPath.slice(1)]
  }
  if (startNodeId && districtIds.has(startNodeId)) {
    if (!externalExit || !exitRoomId || !district) return []
    const outside = pointOnSide(externalExit.externalSide!)
    const inside = pointOnSide(externalExit.externalSide === 1 ? -1 : 1)
    const districtPath = planDistrictPath(start, district.entryId, district)
    const homePath = planRoomDoorwayPath(inside, goal, rooms, portals, exitRoomId, goalNodeId, doorStates)
    if (!districtPath.length || !homePath.length) return []
    return [...districtPath, new THREE.Vector3(externalExit.center.x, externalExit.elevation, externalExit.center.z), inside, ...homePath]
  }
  return planRoomDoorwayPath(start, goal, rooms, portals, startNodeId, goalNodeId, doorStates)
}

function disposeTree(group: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>()
  const materials = new Set<THREE.Material>()
  group.traverse(object => {
    const item = object as THREE.Mesh
    if (item.geometry) geometries.add(item.geometry)
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => materials.add(value))
    else if (material) materials.add(material)
  })
  geometries.forEach(geometry => geometry.dispose())
  materials.forEach(material => material.dispose())
}

export function resolveNpcSpawn(presence: NpcPresence, context: NpcSpawnContext = {}): THREE.Vector3 {
  const rooms = context.rooms ?? []
  const colliders = context.colliders ?? []
  const portals = context.portals ?? []
  const room = rooms.find(candidate => candidate.room_id === presence.room_id) ?? rooms[0]
  const offsetX = Number(presence.target?.[0])
  const offsetY = Number(presence.target?.[1])
  const offsetZ = Number(presence.target?.[2])
  const x = (room?.center?.x ?? 0) + (Number.isFinite(offsetX) ? offsetX : 0)
  const z = (room?.center?.z ?? 0) + (Number.isFinite(offsetZ) ? offsetZ : 0)
  const y = Number.isFinite(offsetY) ? offsetY : room?.elevation ?? 0
  const target = new THREE.Vector3(x, y, z)
  if (room?.polygon?.length && !pointInPolygon(x, z, room.polygon)) {
    target.x = room.center.x
    target.z = room.center.z
  }
  resolveCollisions(target, colliders, NPC_RADIUS)
  for (const portal of portals) {
    if (portal.walkable === false) continue
    const tangentX = Number(portal.tangent?.x)
    const tangentZ = Number(portal.tangent?.z)
    const normalX = Number(portal.normal?.x)
    const normalZ = Number(portal.normal?.z)
    if (![tangentX, tangentZ, normalX, normalZ].every(Number.isFinite)) continue
    const dx = target.x - portal.center.x
    const dz = target.z - portal.center.z
    const along = Math.abs(dx * tangentX + dz * tangentZ)
    const across = Math.abs(dx * normalX + dz * normalZ)
    if (along > (portal.halfWidth || 0) + NPC_RADIUS || across > 0.45) continue
    for (const sign of [1, -1]) {
      const candidate = target.clone()
      candidate.x += normalX * sign * 0.6
      candidate.z += normalZ * sign * 0.6
      if (!room?.polygon?.length || pointInPolygon(candidate.x, candidate.z, room.polygon)) {
        resolveCollisions(candidate, colliders, NPC_RADIUS)
        if (!room?.polygon?.length || pointInPolygon(candidate.x, candidate.z, room.polygon)) {
          target.copy(candidate)
          break
        }
      }
    }
  }
  return target
}

function resolveNpcTarget(presence: NpcPresence, context: NpcSpawnContext): THREE.Vector3 {
  if (presence.destination_id && context.district) {
    const node = context.district.nodes.find(candidate => candidate.id === presence.destination_id)
    if (node) return new THREE.Vector3(node.position.x, node.position.y, node.position.z)
  }
  return resolveNpcSpawn(presence, context)
}

function buildEntry(
  presence: NpcPresence,
  context: NpcSpawnContext,
): NpcEntry {
  const color = new THREE.Color(presence.color || '#6fbf73')
  const outfitMaterial = new THREE.MeshStandardMaterial({ color, roughness: 0.75 })
  const skin = new THREE.MeshStandardMaterial({ color: 0xe7bb95, roughness: 0.9 })
  const badgeMaterial = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.4 })
  const spawn = resolveNpcSpawn({ ...presence, destination_id: undefined }, context)
  const target = resolveNpcTarget(presence, context)
  const npc = new THREE.Group()
  npc.name = `npc-${presence.npc_id}`
  npc.position.copy(presence.destination_id ? spawn : target)
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.4, 4, 10), outfitMaterial)
  torso.position.y = 0.95
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), skin)
  head.position.y = 1.46
  npc.add(torso, head)
  const arms: THREE.Mesh[] = []
  const legs: THREE.Mesh[] = []
  for (const side of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.36, 4, 8), skin)
    arm.position.set(side * 0.25, 1, 0)
    const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.42, 4, 8), outfitMaterial)
    leg.position.set(side * 0.1, 0.38, 0)
    arms.push(arm)
    legs.push(leg)
    npc.add(arm, leg)
  }
  const badge = new THREE.Mesh(new THREE.SphereGeometry(0.05, 10, 8), badgeMaterial)
  badge.position.set(0, 1.72, 0)
  npc.add(badge)
  npc.traverse(object => {
    object.userData.npcId = presence.npc_id
    object.castShadow = true
    object.receiveShadow = true
  })
  const entry: NpcEntry = {
    presence, target, waypoints: [target.clone()], mesh: npc, phase: Math.random() * Math.PI * 2,
    outfitMaterial, badgeMaterial, currentRoomId: presence.room_id,
    destinationId: presence.destination_id ?? presence.room_id, navigationState: 'idle',
  }
  if (presence.destination_id) {
    const planned = planDoorwayPath(spawn, target, context.rooms ?? [], context.portals ?? [], presence.room_id,
      presence.destination_id, context.doorStates, context.district)
    entry.waypoints = planned
    entry.navigationState = planned.length ? 'moving' : 'unreachable'
  }
  return entry
}

export function createNpcLayer(
  presences: readonly NpcPresence[],
  colliders: readonly WallCollider[] = [],
  rooms: readonly SpatialRoom[] = [],
  portals: readonly Portal[] = [],
  doorStates: Readonly<Record<string, boolean>> = {},
  district?: DistrictNavigation,
): NpcLayer {
  const group = new THREE.Group()
  group.name = 'world-inhabitants'
  const entries = new Map<string, NpcEntry>()
  let activeContext: NpcSpawnContext = { colliders, rooms, portals, doorStates, district }

  const updatePresences = (
    next: readonly NpcPresence[],
    nextColliders: readonly WallCollider[] = activeContext.colliders ?? [],
    nextRooms: readonly SpatialRoom[] = activeContext.rooms ?? [],
    nextPortals: readonly Portal[] = activeContext.portals ?? [],
    nextDoorStates: Readonly<Record<string, boolean>> = activeContext.doorStates ?? {},
    nextDistrict: DistrictNavigation | undefined = activeContext.district,
  ) => {
    const previousContext = activeContext
    const topologyChanged = !sameColliders(nextColliders, previousContext.colliders) || nextRooms !== previousContext.rooms
      || nextPortals !== previousContext.portals || nextDoorStates !== previousContext.doorStates
      || nextDistrict !== previousContext.district
    activeContext = { colliders: nextColliders, rooms: nextRooms, portals: nextPortals, doorStates: nextDoorStates, district: nextDistrict }
    const seen = new Set<string>()
    for (const presence of next) {
      if (!presence.enabled) continue
      seen.add(presence.npc_id)
      const existing = entries.get(presence.npc_id)
      if (existing) {
        const target = resolveNpcTarget(presence, activeContext)
        const moved = existing.target.distanceTo(target) > 0.2
        const destinationId = presence.destination_id ?? presence.room_id
        const destinationChanged = existing.destinationId !== destinationId
        existing.presence = presence
        existing.target.copy(target)
        if (moved || destinationChanged || topologyChanged) {
          const planned = planDoorwayPath(existing.mesh.position, target, nextRooms, nextPortals, existing.currentRoomId, destinationId, nextDoorStates, nextDistrict)
          existing.waypoints = planned
          existing.destinationId = destinationId
          existing.pendingRoomId = undefined
          existing.pendingExit = undefined
          existing.navigationState = planned.length ? 'moving' : 'unreachable'
        }
        const color = new THREE.Color(presence.color || '#6fbf73')
        existing.outfitMaterial.color.copy(color)
        existing.badgeMaterial.color.copy(color)
        existing.badgeMaterial.emissive.copy(color)
        continue
      }
      const entry = buildEntry(presence, activeContext)
      entries.set(presence.npc_id, entry)
      group.add(entry.mesh)
    }
    for (const [npcId, entry] of entries) {
      if (seen.has(npcId)) continue
      group.remove(entry.mesh)
      disposeTree(entry.mesh)
      entries.delete(npcId)
    }
  }

  updatePresences(presences, colliders, rooms, portals)

  return {
    group,
    update(dt, elapsed) {
      const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
      for (const entry of entries.values()) {
        if (!entry.waypoints.length && entry.navigationState === 'unreachable') continue
        if (entry.navigationState === 'blocked') continue
        const goal = entry.waypoints[0] ?? entry.target
        const dx = goal.x - entry.mesh.position.x
        const dz = goal.z - entry.mesh.position.z
        const distance = Math.hypot(dx, dz)
        if (distance > 0.12) {
          const step = Math.min(distance, safeDt * 0.85)
          const candidate = new THREE.Vector3(
            entry.mesh.position.x + (dx / distance) * step,
            goal.y,
            entry.mesh.position.z + (dz / distance) * step,
          )
          const beforeDistance = distance
          resolveCollisions(candidate, activeContext.colliders ?? [], NPC_RADIUS)
          const remaining = Math.hypot(goal.x - candidate.x, goal.z - candidate.z)
          if (remaining >= beforeDistance - 0.002) {
            entry.navigationState = 'blocked'
            continue
          }
          entry.navigationState = 'moving'
          entry.mesh.position.x = candidate.x
          entry.mesh.position.z = candidate.z
          entry.mesh.rotation.y = Math.atan2(dx, dz)
          entry.mesh.position.y = goal.y + Math.abs(Math.sin(elapsed * 6 + entry.phase)) * 0.035
        } else if (entry.waypoints.length > 1) {
          entry.waypoints.shift()
          // Track the room on the far side; commit ownership after reaching that exit waypoint.
          const portal = (activeContext.portals ?? []).find(candidate =>
            candidate.transitional && Math.hypot(candidate.center.x - goal.x, candidate.center.z - goal.z) < 0.01)
          if (portal) {
            const next = entry.waypoints[0]
            if (next) {
              const side = (next.x - portal.center.x) * portal.normal.x + (next.z - portal.center.z) * portal.normal.z
              const room = portal.externalNodeId
                ? (Math.sign(side) === portal.externalSide ? portal.externalNodeId : portal.fromRoomId)
                : (side > 0 ? portal.toRoomId : portal.fromRoomId)
              if (room && portal.roomIds.includes(room)) {
                entry.pendingRoomId = room
                entry.pendingExit = { x: next.x, z: next.z }
              }
            }
          }
          if (entry.pendingRoomId && entry.pendingExit
            && Math.hypot(goal.x - entry.pendingExit.x, goal.z - entry.pendingExit.z) < 0.01) {
            entry.currentRoomId = entry.pendingRoomId
            entry.pendingRoomId = undefined
            entry.pendingExit = undefined
          }
        } else {
          entry.navigationState = 'idle'
          entry.currentRoomId = entry.destinationId
          entry.mesh.position.y = entry.target.y + Math.sin(elapsed * 1.6 + entry.phase) * 0.004
        }
      }
    },
    updatePresences,
    navigationState: npcId => entries.get(npcId)?.navigationState ?? null,
    currentRoomId: npcId => entries.get(npcId)?.currentRoomId ?? null,
    snapshots: () => [...entries.values()].map(entry => ({
      npcId: entry.presence.npc_id,
      state: entry.navigationState,
      locationId: entry.currentRoomId,
      destinationId: entry.destinationId,
      position: [entry.mesh.position.x, entry.mesh.position.y, entry.mesh.position.z],
    })),
    dispose: () => {
      disposeTree(group)
      group.clear()
    },
  }
}
