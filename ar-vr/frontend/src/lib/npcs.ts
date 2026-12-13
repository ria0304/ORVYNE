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
  /** Live world-space position, when known from simulation snapshots. */
  position?: [number, number, number]
  history?: NpcDialogueEntry[]
  destination_id?: VenueId
  /** Shop-specific: which shop this NPC is assigned to (street-shop-N). */
  shop_assignment?: string
  /** Shop-specific: current task within the shop (restocking, serving, idle, break). */
  shop_task?: string
  /** Shop-specific: hours when this NPC is active (24h format, e.g. "09-17"). */
  shop_hours?: ShopHours
  /** Shop-specific: role within the shop (shopkeeper, cashier, browser, etc.). */
  shop_role?: ShopStaffRole | ShopperRole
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
  position: [number, number, number]
  locationId: string | null
  destinationId: string | null
}

/** Shop staff roles and their associated tasks. */
export type ShopStaffRole = 'shopkeeper' | 'cashier' | 'stocker' | 'display_attendant' | 'cleaner' | 'shop_assistant' | 'barista'
export type ShopperRole = 'browser' | 'shopper' | 'window_shopper'

/** Shop task states for staff and shoppers. */
export type ShopTask = 'working' | 'restocking' | 'on_break' | 'idle' | 'browsing'

/** Shop opening hours schedule (24h format), as reported by the gateway. */
export interface ShopHours {
  opens: number  // 0-23
  closes: number // 0-23
  is_open_now?(opensAt: number, closesAt: number): boolean
}

export interface NpcLayer {
  group: THREE.Group
  update(dt: number, elapsed: number, dynamicColliders?: readonly WallCollider[], focus?: { x: number; z: number } | null, talkingNpcId?: string | null): void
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
  /** Live meshes (for streaming/LOD registration by the host renderer). */
  meshes(): Array<{ npcId: string; mesh: THREE.Group }>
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
  crowdBlocked?: boolean
  blockedSince?: number
  lastReplanAt?: number
  lastShopDialogue?: string
  /** Neighbour greeting pause: until when (elapsed seconds) and with whom. */
  socialUntil?: number
  socialWithId?: string
  socialCooldownUntil?: number
  arms: THREE.Mesh[]
  legs: THREE.Mesh[]
  head: THREE.Mesh
  torso: THREE.Mesh
}

const NPC_RADIUS = 0.25

export type NpcLodTier = 'full' | 'reduced' | 'hidden'

/** Distance-based level of detail for NPC simulation and rendering. */
export function npcLodTier(distance: number): NpcLodTier {
  if (!Number.isFinite(distance) || distance > 80) return 'hidden'
  if (distance > 35) return 'reduced'
  return 'full'
}

// A walker that is already at its final waypoint but cannot close the last
// half-metre because another actor (the player) is standing on it should settle
// there instead of freezing forever in the "blocked" state.
const NPC_ARRIVAL_RADIUS = 0.9

export function nearestNpc(
  position: { x: number; z: number },
  presences: readonly NpcPresence[],
  maxDistance = 2.2,
): NpcPresence | null {
  let best: { npc: NpcPresence; distance: number } | null = null
  for (const npc of presences) {
    if (!npc.enabled) continue
    const px = Number.isFinite(npc.position?.[0]) ? (npc.position as [number, number, number])[0] : npc.target[0]
    const pz = Number.isFinite(npc.position?.[2]) ? (npc.position as [number, number, number])[2] : npc.target[2]
    const d = Math.hypot(px - position.x, pz - position.z)
    if (d <= maxDistance && (!best || d < best.distance)) best = { npc, distance: d }
  }
  return best?.npc ?? null
}


function sameColliders(a: readonly WallCollider[] | undefined, b: readonly WallCollider[] | undefined) {
  if (a === b) return true
  if (!a || !b || a.length !== b.length) return false
  for (let i = 0; i < a.length; i++) {
    const left = a[i], right = b[i]
    if (left.ax !== right.ax || left.az !== right.az || left.bx !== right.bx || left.bz !== right.bz || left.r !== right.r
      || left.kind !== right.kind || left.furnitureId !== right.furnitureId) return false
  }
  return true
}

function pointSegmentDistance(x: number, z: number, collider: WallCollider) {
  const dx = collider.bx - collider.ax, dz = collider.bz - collider.az
  const lengthSq = dx * dx + dz * dz
  const t = lengthSq ? Math.max(0, Math.min(1, ((x - collider.ax) * dx + (z - collider.az) * dz) / lengthSq)) : 0
  return Math.hypot(x - collider.ax - dx * t, z - collider.az - dz * t)
}

function segmentsIntersect(a: THREE.Vector3, b: THREE.Vector3, c: WallCollider) {
  const orient = (px: number, pz: number, qx: number, qz: number, rx: number, rz: number) => (qx - px) * (rz - pz) - (qz - pz) * (rx - px)
  const onSegment = (px: number, pz: number, qx: number, qz: number, rx: number, rz: number) =>
    qx <= Math.max(px, rx) + 1e-8 && qx + 1e-8 >= Math.min(px, rx)
    && qz <= Math.max(pz, rz) + 1e-8 && qz + 1e-8 >= Math.min(pz, rz)
  const a1 = orient(a.x, a.z, b.x, b.z, c.ax, c.az), a2 = orient(a.x, a.z, b.x, b.z, c.bx, c.bz)
  const b1 = orient(c.ax, c.az, c.bx, c.bz, a.x, a.z), b2 = orient(c.ax, c.az, c.bx, c.bz, b.x, b.z)
  if (((a1 > 0 && a2 < 0) || (a1 < 0 && a2 > 0)) && ((b1 > 0 && b2 < 0) || (b1 < 0 && b2 > 0))) return true
  return (Math.abs(a1) < 1e-8 && onSegment(a.x, a.z, c.ax, c.az, b.x, b.z))
    || (Math.abs(a2) < 1e-8 && onSegment(a.x, a.z, c.bx, c.bz, b.x, b.z))
    || (Math.abs(b1) < 1e-8 && onSegment(c.ax, c.az, a.x, a.z, c.bx, c.bz))
    || (Math.abs(b2) < 1e-8 && onSegment(c.ax, c.az, b.x, b.z, c.bx, c.bz))
}

function segmentClear(a: THREE.Vector3, b: THREE.Vector3, colliders: readonly WallCollider[]) {
  const samePoint = a.distanceTo(b) <= 1e-6
  return colliders.every(collider => {
    const min = NPC_RADIUS + collider.r + 0.025
    if (samePoint) return pointSegmentDistance(a.x, a.z, collider) >= min
    if (segmentsIntersect(a, b, collider)) return false
    return Math.min(
      pointSegmentDistance(a.x, a.z, collider), pointSegmentDistance(b.x, b.z, collider),
      pointSegmentDistance(collider.ax, collider.az, { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: 0 }),
      pointSegmentDistance(collider.bx, collider.bz, { ax: a.x, az: a.z, bx: b.x, bz: b.z, r: 0 }),
    ) >= min
  })
}

/** Insert a short visibility-graph detour around movable furniture, keeping the validated world route intact. */
function routeAroundFurniture(startPosition: THREE.Vector3, path: readonly THREE.Vector3[], colliders: readonly WallCollider[]) {
  if (!path.length) return []
  const result = [startPosition]
  for (let index = 0; index < path.length; index++) {
    const start = result[result.length - 1], goal = path[index]
    if (start.distanceTo(goal) < 0.01) continue
    if (segmentClear(start, goal, colliders)) { result.push(goal); continue }
    const blockers = colliders.filter(collider => (collider.kind === 'furniture' || collider.kind === 'vehicle')
      && !segmentClear(start, goal, [collider]))
    if (!blockers.length || colliders.some(collider => collider.kind !== 'furniture' && collider.kind !== 'vehicle'
      && !segmentClear(start, goal, [collider]))) { result.push(goal); continue }

    const candidates = new Map<string, THREE.Vector3>()
    const addRing = (x: number, z: number, radius: number) => {
      for (let point = 0; point < 12; point++) {
        const angle = point * Math.PI / 6
        const candidate = new THREE.Vector3(x + Math.cos(angle) * radius, start.y, z + Math.sin(angle) * radius)
        if (!colliders.every(collider => pointSegmentDistance(candidate.x, candidate.z, collider) >= collider.r + NPC_RADIUS + 0.025)) continue
        candidates.set(`${candidate.x.toFixed(3)}:${candidate.z.toFixed(3)}`, candidate)
      }
    }
    for (const obstacle of blockers) {
      const length = Math.hypot(obstacle.bx - obstacle.ax, obstacle.bz - obstacle.az)
      const radius = obstacle.r + NPC_RADIUS + 0.18
      addRing(obstacle.ax, obstacle.az, radius)
      if (length > 0.01) addRing(obstacle.bx, obstacle.bz, radius)
      if (length > 1) addRing((obstacle.ax + obstacle.bx) / 2, (obstacle.az + obstacle.bz) / 2, radius)
    }
    const nodes = [start, ...candidates.values(), goal]
    const goalIndex = nodes.length - 1
    const costs = nodes.map(() => Infinity), previous = nodes.map(() => -1), visited = nodes.map(() => false)
    costs[0] = 0
    for (let iteration = 0; iteration < nodes.length; iteration++) {
      let current = -1
      for (let node = 0; node < nodes.length; node++) if (!visited[node] && (current < 0 || costs[node] < costs[current])) current = node
      if (current < 0 || !Number.isFinite(costs[current])) break
      if (current === goalIndex) break
      visited[current] = true
      for (let next = 1; next < nodes.length; next++) {
        if (visited[next] || !segmentClear(nodes[current], nodes[next], colliders)) continue
        const cost = costs[current] + nodes[current].distanceTo(nodes[next])
        if (cost >= costs[next]) continue
        costs[next] = cost
        previous[next] = current
      }
    }
    if (!Number.isFinite(costs[goalIndex])) return []
    const detour: THREE.Vector3[] = []
    for (let at = goalIndex; at > 0; at = previous[at]) {
      if (previous[at] < 0 || detour.length > nodes.length) return []
      detour.push(nodes[at])
    }
    result.push(...detour.reverse())
  }
  return result.slice(1)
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
    let districtPath = planDistrictPath(outside, goalNodeId, district)
  if (!districtPath.length) districtPath = planDistrictPath({ x: externalExit.center.x, z: externalExit.center.z }, goalNodeId, district)
  if (!districtPath.length) return []
  const districtStart = districtPath[0]
  const outsidePoint = new THREE.Vector3(outside.x, districtStart?.y ?? outside.y, outside.z)
  const exitPoint = new THREE.Vector3(externalExit.center.x, outsidePoint.y, externalExit.center.z)
  const trimmedDistrict = districtPath.filter((point, index) => index > 0 || point.distanceTo(outsidePoint) > 0.05)
  return [...homePath, exitPoint, outsidePoint, ...trimmedDistrict]
  }
  if (startNodeId && districtIds.has(startNodeId)) {
    if (!externalExit || !exitRoomId || !district) return []
    const outside = pointOnSide(externalExit.externalSide!)
    const inside = pointOnSide(externalExit.externalSide === 1 ? -1 : 1)
    const districtPath = planDistrictPath(start, district.entryId, district)
    const homePath = planRoomDoorwayPath(inside, goal, rooms, portals, exitRoomId, goalNodeId, doorStates)
    if (!districtPath.length || !homePath.length) return []
    const exitPoint = new THREE.Vector3(externalExit.center.x, externalExit.elevation, externalExit.center.z)
    const insidePoint = new THREE.Vector3(inside.x, exitPoint.y, inside.z)
    const trimmedHome = homePath.filter((point, index) => index > 0 || point.distanceTo(insidePoint) > 0.05)
    return [...districtPath, exitPoint, insidePoint, ...trimmedHome]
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

function roleBadgeColor(role: string) {
  switch (role) {
    case 'shop_assistant': return '#f59e0b'
    case 'visitor': return '#22d3ee'
    case 'maker': return '#e0a96d'
    case 'gardener': return '#86efac'
    case 'reader': return '#93c5fd'
    case 'shopkeeper':
    case 'shop_keeper': return '#8b5a2b'
    case 'shop_assistant': return '#f59e8b'
    case 'barista': return '#c49a6c'
    case 'cashier': return '#dc2626'
    case 'stocker': return '#65a30d'
    case 'display_attendant': return '#d97706'
    case 'cleaner': return '#059669'
    case 'browser': return '#7f1d1d'
    case 'shopper': return '#be185d'
    case 'window_shopper': return '#ea580c'
    default: return '#c4b5fd'
  }
}

function shopHoursIsOpen(nowHour: number, opens: number, closes: number): boolean {
  if (opens < closes) return nowHour >= opens && nowHour < closes
  // Overnight shift (e.g. 22 to 06): open now OR now before close
  return nowHour >= opens || nowHour < closes
}

/** One in-world day in the city simulation (matches ThreeViewer's clock). */
export const NPC_DAY_LENGTH_SECONDS = 120

/** World-clock hour (0–23) from the simulation elapsed time. */
export function worldHourFromElapsed(elapsed: number): number {
  if (!Number.isFinite(elapsed) || elapsed < 0) return 0
  const withinDay = elapsed % NPC_DAY_LENGTH_SECONDS
  return Math.floor((withinDay / NPC_DAY_LENGTH_SECONDS) * 24) % 24
}

const SHOP_STAFF_ROLES: ReadonlySet<string> = new Set([
  'shopkeeper', 'cashier', 'stocker', 'display_attendant', 'cleaner', 'shop_assistant', 'barista',
])

const normaliseRole = (value: string | undefined) => (value ?? '').toLowerCase().replace(/[\s-]+/g, '_')

/** Staff serve and restock; shoppers browse. Accepts either role field. */
export function isShopStaff(presence: Pick<NpcPresence, 'role'> & { shop_role?: string }): boolean {
  const shopRole = normaliseRole(presence.shop_role)
  if (SHOP_STAFF_ROLES.has(shopRole)) return true
  const role = normaliseRole(presence.role)
  return role.startsWith('staff') || SHOP_STAFF_ROLES.has(role)
    || role.includes('shopkeeper') || role.includes('shop_keeper') || role.includes('shop_assistant')
    || role === 'barista' || role.includes('cashier')
}

export interface ShopBehaviour {
  task: ShopTask
  dialogue: string
}

/**
 * What a shop inhabitant is doing right now: closed shops idle, open shops
 * cycle serve → restock → break → idle. Pure (hour + phase in, behaviour
 * out) so schedules are testable without a running world.
 */
export function resolveShopBehaviour(input: {
  isStaff: boolean
  isOpen: boolean
  /** Task-cycle phase within one cycle, 0..1 (or absolute elapsed cycles). */
  phase: number
}): ShopBehaviour {
  if (!input.isOpen) return { task: 'idle', dialogue: 'Shop closed for the day.' }
  const step = Math.floor(((input.phase % 1) + 1) % 1 * 4) % 4
  if (input.isStaff) {
    switch (step) {
      case 0: return { task: 'working', dialogue: 'Welcome in! Let me know if you need a hand.' }
      case 1: return { task: 'restocking', dialogue: 'One moment — just restocking the displays.' }
      case 2: return { task: 'on_break', dialogue: 'Taking a quick break — back in a moment.' }
      default: return { task: 'idle', dialogue: 'Quiet minute. Lovely day for browsing.' }
    }
  }
  switch (step) {
    case 0: return { task: 'browsing', dialogue: 'Just looking, thank you.' }
    case 1: return { task: 'browsing', dialogue: 'Oh, this is lovely.' }
    case 2: return { task: 'idle', dialogue: 'Enjoy your visit!' }
    default: return { task: 'idle', dialogue: 'Have a wonderful day!' }
  }
}

function buildEntry(
  presence: NpcPresence,
  context: NpcSpawnContext,
): NpcEntry {
  const color = new THREE.Color(presence.color || '#6fbf73')
  const outfitMaterial = new THREE.MeshStandardMaterial({ color, roughness: 0.75 })
  const skin = new THREE.MeshStandardMaterial({ color: 0xe7bb95, roughness: 0.9 })
  const badgeMaterial = new THREE.MeshStandardMaterial({ color: roleBadgeColor(presence.role), emissive: new THREE.Color(roleBadgeColor(presence.role)), emissiveIntensity: 0.45 })
  const spawn = resolveNpcSpawn({ ...presence, destination_id: undefined }, context)
  const target = resolveNpcTarget(presence, context)
  const npc = new THREE.Group()
  npc.name = `npc-${presence.npc_id}`
  npc.position.copy(presence.destination_id ? spawn : target)
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.4, 4, 10), outfitMaterial)
  torso.name = 'torso'
  torso.position.y = 0.95
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), skin)
  head.name = 'head'
  head.position.y = 1.46
  npc.add(torso, head)
  const arms: THREE.Mesh[] = []
  const legs: THREE.Mesh[] = []
  for (const side of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.36, 4, 8), skin)
    arm.name = side < 0 ? 'arm-l' : 'arm-r'
    arm.position.set(side * 0.25, 1, 0)
    const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.42, 4, 8), outfitMaterial)
    leg.name = side < 0 ? 'leg-l' : 'leg-r'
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
    arms, legs, head, torso,
  }
  if (presence.destination_id) {
    const planned = routeAroundFurniture(spawn, planDoorwayPath(spawn, target, context.rooms ?? [], context.portals ?? [], presence.room_id,
      presence.destination_id, context.doorStates, context.district), context.colliders ?? [])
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

  const separateSpawn = (entry: NpcEntry) => {
    const origin = entry.mesh.position.clone()
    const tooClose = (point: THREE.Vector3) => {
      for (const other of entries.values()) {
        if (Math.hypot(point.x - other.mesh.position.x, point.z - other.mesh.position.z) < NPC_RADIUS * 2 + 0.06) return true
      }
      return false
    }
    if (!tooClose(origin)) return
    const room = activeContext.rooms?.find(candidate => candidate.room_id === entry.presence.room_id)
    for (const radius of [0.75, 1.0, 1.3]) for (let index = 0; index < 16; index++) {
      const angle = (index / 16) * Math.PI * 2
      const candidate = new THREE.Vector3(origin.x + Math.cos(angle) * radius, origin.y, origin.z + Math.sin(angle) * radius)
      resolveCollisions(candidate, activeContext.colliders ?? [], NPC_RADIUS)
      if (room?.polygon?.length && !pointInPolygon(candidate.x, candidate.z, room.polygon)) continue
      if (tooClose(candidate)) continue
      entry.mesh.position.copy(candidate)
      if (entry.destinationId !== entry.presence.room_id) {
        const path = planDoorwayPath(candidate, entry.target, activeContext.rooms ?? [], activeContext.portals ?? [],
          entry.presence.room_id, entry.destinationId, activeContext.doorStates, activeContext.district)
        entry.waypoints = routeAroundFurniture(candidate, path, activeContext.colliders ?? [])
        entry.navigationState = entry.waypoints.length ? 'moving' : 'unreachable'
      }
      return
    }
    entry.navigationState = 'blocked'
    entry.crowdBlocked = true
  }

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
          const planned = routeAroundFurniture(existing.mesh.position, planDoorwayPath(existing.mesh.position, target, nextRooms, nextPortals, existing.currentRoomId, destinationId, nextDoorStates, nextDistrict), nextColliders)
          existing.waypoints = planned
          existing.destinationId = destinationId
          existing.pendingRoomId = undefined
          existing.pendingExit = undefined
          existing.crowdBlocked = false
          existing.navigationState = planned.length ? 'moving' : 'unreachable'
        }
        const color = new THREE.Color(presence.color || '#6fbf73')
        existing.outfitMaterial.color.copy(color)
        existing.badgeMaterial.color.copy(color)
        existing.badgeMaterial.emissive.copy(color)
        continue
      }
      const entry = buildEntry(presence, activeContext)
      separateSpawn(entry)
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
    update(dt, elapsed, dynamicColliders = [], focus = null, talkingNpcId = null) {
      const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
      const frameColliders = dynamicColliders.length ? [...(activeContext.colliders ?? []), ...dynamicColliders] : (activeContext.colliders ?? [])
      const talkingEntry = talkingNpcId ? entries.get(talkingNpcId) : undefined
      for (const entry of entries.values()) {
        if (focus) {
          const d = Math.hypot(entry.mesh.position.x - focus.x, entry.mesh.position.z - focus.z)
          const tier = npcLodTier(d)
          // Behind you / far away: stop drawing, keep the last position.
          entry.mesh.visible = tier !== 'hidden'
          if (tier === 'hidden') continue
          if (tier === 'reduced' && (Math.floor(elapsed * 2 + entry.phase) % 2) !== 0) continue
        } else {
          entry.mesh.visible = true
        }
        if (!entry.waypoints.length && entry.navigationState === 'unreachable') continue
        if (entry.navigationState === 'blocked' && !entry.crowdBlocked) continue
        const goal = entry.waypoints[0] ?? entry.target
        const dx = goal.x - entry.mesh.position.x
        const dz = goal.z - entry.mesh.position.z
        const distance = Math.hypot(dx, dz)
        const isTalking = talkingNpcId === entry.presence.npc_id && distance < 3
        if (isTalking) {
          entry.navigationState = distance > 0.12 ? 'idle' : entry.navigationState
          if (focus) {
            const fx = focus.x - entry.mesh.position.x
            const fz = focus.z - entry.mesh.position.z
            if (Math.hypot(fx, fz) > 0.01) entry.mesh.rotation.y = Math.atan2(fx, fz)
          }
          entry.mesh.position.y = entry.target.y + Math.sin(elapsed * 1.6 + entry.phase) * 0.004
          entry.arms[0].rotation.x = -0.35 + Math.sin(elapsed * 4 + entry.phase) * 0.08
          entry.arms[1].rotation.x = -0.35 - Math.sin(elapsed * 4 + entry.phase) * 0.08
          entry.legs[0].rotation.x = 0
          entry.legs[1].rotation.x = 0
          entry.head.rotation.y = Math.sin(elapsed * 2.2 + entry.phase) * 0.18
          entry.head.position.y = 1.46 + Math.sin(elapsed * 3 + entry.phase) * 0.01
          continue
        }
        // Neighbours notice a nearby conversation: turn the head toward the
        // speaker (clamped — heads do not spin) without stopping their feet.
        if (talkingEntry && talkingEntry !== entry) {
          const tx = talkingEntry.mesh.position.x - entry.mesh.position.x
          const tz = talkingEntry.mesh.position.z - entry.mesh.position.z
          if (Math.hypot(tx, tz) < 5) {
            const worldYaw = Math.atan2(tx, tz)
            let localYaw = worldYaw - entry.mesh.rotation.y
            while (localYaw > Math.PI) localYaw -= Math.PI * 2
            while (localYaw < -Math.PI) localYaw += Math.PI * 2
            entry.head.rotation.y = Math.max(-0.6, Math.min(0.6, localYaw))
          }
        }
        // Neighbours greet: when paths bring two inhabitants close, they pause,
        // face each other for a beat, then carry on (with a cooldown so the
        // same pair does not stop at every meeting).
        if (entry.socialUntil !== undefined && elapsed < entry.socialUntil) {
          const partner = entry.socialWithId ? entries.get(entry.socialWithId) : undefined
          if (partner) {
            const dx = partner.mesh.position.x - entry.mesh.position.x
            const dz = partner.mesh.position.z - entry.mesh.position.z
            if (Math.hypot(dx, dz) > 0.01) entry.mesh.rotation.y = Math.atan2(dx, dz)
          }
          entry.arms[0].rotation.x = -0.35 + Math.sin(elapsed * 4 + entry.phase) * 0.12
          entry.arms[1].rotation.x = -0.35 - Math.sin(elapsed * 4 + entry.phase) * 0.12
          entry.legs[0].rotation.x = 0
          entry.legs[1].rotation.x = 0
          continue
        }
        entry.socialUntil = undefined
        entry.socialWithId = undefined
        if (!entry.socialCooldownUntil || elapsed >= entry.socialCooldownUntil) {
          for (const other of entries.values()) {
            if (other === entry || other.navigationState === 'unreachable') continue
            if (other.socialUntil !== undefined && elapsed < other.socialUntil) continue
            const dx = other.mesh.position.x - entry.mesh.position.x
            const dz = other.mesh.position.z - entry.mesh.position.z
            const gap = Math.hypot(dx, dz)
            if (gap > 0.01 && gap < 1.15) {
              entry.socialUntil = elapsed + 1.4
              entry.socialWithId = other.presence.npc_id
              entry.socialCooldownUntil = elapsed + 25
              other.socialUntil = elapsed + 1.4
              other.socialWithId = entry.presence.npc_id
              other.socialCooldownUntil = elapsed + 25
              break
            }
          }
        }
        if (distance > 0.12) {
          // Inhabitants walk at a believable human pace; the dt clamp keeps
          // long frames from producing a visible teleport.
          const step = Math.min(distance, safeDt * 1.6, 0.09)
          const forwardX = dx / distance, forwardZ = dz / distance
          let conflictingNpcId = ''
          const conflicts = (point: THREE.Vector3) => {
            conflictingNpcId = ''
            // The player is a person too: yield/sidestep rather than walking
            // through them. (No conflicting id — the sidestep uses our heading.)
            if (focus && Math.hypot(point.x - focus.x, point.z - focus.z) < NPC_RADIUS * 2 + 0.06) return true
            for (const other of entries.values()) {
              if (other === entry || other.navigationState === 'unreachable') continue
              if (Math.hypot(point.x - other.mesh.position.x, point.z - other.mesh.position.z) < NPC_RADIUS * 2 + 0.06) {
                conflictingNpcId = other.presence.npc_id
                return true
              }
            }
            return false
          }
          const makeCandidate = (sidestep: -1 | 0 | 1) => {
            let directionX = forwardX, directionZ = forwardZ
            if (sidestep) {
              const other = entries.get(conflictingNpcId)
              let referenceX = forwardX, referenceZ = forwardZ
              if (other && entry.presence.npc_id.localeCompare(other.presence.npc_id) > 0 && other.waypoints.length) {
                const otherGoal = other.waypoints[0]
                const otherDx = otherGoal.x - other.mesh.position.x, otherDz = otherGoal.z - other.mesh.position.z
                const otherLength = Math.hypot(otherDx, otherDz)
                if (otherLength > 0.001) { referenceX = otherDx / otherLength; referenceZ = otherDz / otherLength }
              }
              const participantSide = entry.presence.npc_id.localeCompare(conflictingNpcId) < 0 ? 1 : -1
              const lateral = sidestep * participantSide
              // Step fully sideways while avoiding: blending forward motion into a
              // small step can keep the two capsules inside the conflict radius.
              directionX = -referenceZ * lateral
              directionZ = referenceX * lateral
            }
            const candidate = new THREE.Vector3(
              entry.mesh.position.x + directionX * step,
              goal.y,
              entry.mesh.position.z + directionZ * step,
            )
            resolveCollisions(candidate, frameColliders, NPC_RADIUS)
            if (conflicts(candidate)) return null
            const progress = Math.hypot(goal.x - candidate.x, goal.z - candidate.z)
            // A sidestep may briefly fail to close distance, but must not walk away.
            const minProgress = Math.min(0.002, step * 0.5)
            if (sidestep ? progress > distance + step * 0.5 : progress >= distance - minProgress) return null
            return candidate
          }
          let candidate = makeCandidate(0)
          if (!candidate && conflicts(new THREE.Vector3(
            entry.mesh.position.x + forwardX * step, goal.y, entry.mesh.position.z + forwardZ * step,
          ))) {
            candidate = makeCandidate(1) ?? makeCandidate(-1)
          }
          if (!candidate) {
            // The final waypoint is often the room centre, which is exactly
            // where the player is standing. When the only thing in the way is
            // that dynamic actor and the remaining path is clear of walls and
            // furniture, treat the walker as arrived rather than stuck.
            const settledAtGoal = !conflictingNpcId
              && entry.waypoints.length <= 1
              && distance <= NPC_ARRIVAL_RADIUS
              && segmentClear(entry.mesh.position, goal, activeContext.colliders ?? [])
            if (settledAtGoal) {
              entry.navigationState = 'idle'
              entry.crowdBlocked = false
              entry.blockedSince = undefined
              entry.currentRoomId = entry.destinationId
              entry.mesh.position.y = entry.target.y + Math.sin(elapsed * 1.6 + entry.phase) * 0.004
              entry.arms[0].rotation.x = 0
              entry.arms[1].rotation.x = 0
              entry.legs[0].rotation.x = 0
              entry.legs[1].rotation.x = 0
              continue
            }
            entry.navigationState = 'blocked'
            entry.crowdBlocked = !!conflictingNpcId
            entry.blockedSince = entry.blockedSince ?? elapsed
            const blockedFor = elapsed - (entry.blockedSince ?? elapsed)
            const canReplan = blockedFor > 1.2 && (entry.lastReplanAt == null || elapsed - entry.lastReplanAt > 1.5)
            if (canReplan) {
              entry.lastReplanAt = elapsed
              const planned = routeAroundFurniture(entry.mesh.position, planDoorwayPath(entry.mesh.position, entry.target, activeContext.rooms ?? [], activeContext.portals ?? [], entry.currentRoomId, entry.destinationId, activeContext.doorStates, activeContext.district), activeContext.colliders ?? [])
              if (planned.length) {
                entry.waypoints = planned
                entry.navigationState = 'moving'
                entry.crowdBlocked = false
                entry.blockedSince = undefined
              } else if (blockedFor > 4) {
                entry.navigationState = 'unreachable'
              }
            }
            continue
          }
          entry.crowdBlocked = false
          entry.blockedSince = undefined
          entry.navigationState = 'moving'
          entry.mesh.position.x = candidate.x
          entry.mesh.position.z = candidate.z
          entry.mesh.rotation.y = Math.atan2(dx, dz)
          entry.mesh.position.y = goal.y + Math.abs(Math.sin(elapsed * 6 + entry.phase)) * 0.035
          const walk = Math.sin(elapsed * 7 + entry.phase) * 0.55
          entry.arms[0].rotation.x = walk
          entry.arms[1].rotation.x = -walk
          entry.legs[0].rotation.x = -walk
          entry.legs[1].rotation.x = walk
          entry.head.rotation.y = Math.sin(elapsed * 1.2 + entry.phase) * 0.08
          entry.torso.rotation.y = 0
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
          if (activeContext.district && entry.currentRoomId && activeContext.district.nodes.some(node => node.id === entry.currentRoomId)) {
            const near = activeContext.district.nodes
              .filter(node => node.kind !== 'junction')
              .map(node => ({ id: node.id, d: Math.hypot(node.position.x - entry.mesh.position.x, node.position.z - entry.mesh.position.z) }))
              .sort((a, b) => a.d - b.d)[0]
            if (near && near.d < 1.2) entry.currentRoomId = near.id
          }
        } else {
          entry.navigationState = 'idle'
          entry.currentRoomId = entry.destinationId
          entry.mesh.position.y = entry.target.y + Math.sin(elapsed * 1.6 + entry.phase) * 0.004
          entry.arms[0].rotation.x = 0
          entry.arms[1].rotation.x = 0
          entry.legs[0].rotation.x = 0
          entry.legs[1].rotation.x = 0
          entry.head.rotation.y = Math.sin(elapsed * 0.8 + entry.phase) * 0.12
        }

        // ── Shop-specific behaviour scheduling ───────────────────────────────────────
        // Routines run on the world clock (the same elapsed the city uses),
        // not the player's real-world hour, and staff are detected from their
        // actual shop role. The badge shows the current task; the outfit keeps
        // its own colour, and history only records a line when the task changes.
        const shopAssignment = entry.presence.shop_assignment
        if (shopAssignment) {
          const nowHour = worldHourFromElapsed(elapsed)
          const hours = entry.presence.shop_hours
          const isShopOpen = Boolean(hours && shopHoursIsOpen(nowHour, hours.opens, hours.closes))
          const taskDuration = 60 // seconds per task cycle
          const behaviour = resolveShopBehaviour({
            isStaff: isShopStaff(entry.presence),
            isOpen: isShopOpen,
            phase: (elapsed / taskDuration) % 1,
          })
          const taskColors: Record<ShopTask, string> = {
            working: '#f59e0b', restocking: '#65a30d', on_break: '#fbbf24', idle: '#8b5a2b', browsing: '#7f1d1d',
          }
          if (entry.badgeMaterial) {
            entry.badgeMaterial.color.set(taskColors[behaviour.task] || '#6fbf73')
            entry.badgeMaterial.emissive.set(taskColors[behaviour.task] || '#6fbf73')
          }
          if (entry.lastShopDialogue !== behaviour.dialogue) {
            entry.lastShopDialogue = behaviour.dialogue
            entry.presence.shop_task = behaviour.task
            entry.presence.dialogue = behaviour.dialogue
            const history = (entry.presence.history ??= [])
            if (history.length < 50) history.push({ reply: behaviour.dialogue, hour: nowHour, at: 'shop' })
          }
          // Behaviour execution: the task becomes visible movement. Serving
          // staff turn to a nearby customer and wave; restocking staff work
          // with both arms forward; everyone else settles their arms.
          const playerDistance = focus
            ? Math.hypot(focus.x - entry.mesh.position.x, focus.z - entry.mesh.position.z)
            : Number.POSITIVE_INFINITY
          if (isShopStaff(entry.presence) && behaviour.task === 'working' && playerDistance < 3.5 && focus) {
            entry.mesh.rotation.y = Math.atan2(focus.x - entry.mesh.position.x, focus.z - entry.mesh.position.z)
            entry.arms[1].rotation.z = -2.3 + Math.sin(elapsed * 6 + entry.phase) * 0.45
            entry.arms[1].rotation.x = -0.3
          } else if (behaviour.task === 'restocking') {
            entry.arms[0].rotation.x = -0.9 + Math.sin(elapsed * 3 + entry.phase) * 0.25
            entry.arms[1].rotation.x = -0.9 - Math.sin(elapsed * 3 + entry.phase) * 0.25
            entry.arms[0].rotation.z = 0
            entry.arms[1].rotation.z = 0
          } else if (behaviour.task === 'browsing') {
            // Shoppers actually handle stock: one arm up toward the shelf,
            // drifting as they look along the display.
            entry.arms[0].rotation.x = -0.85 + Math.sin(elapsed * 0.7 + entry.phase) * 0.18
            entry.arms[1].rotation.x = -0.15
            entry.arms[0].rotation.z = 0
            entry.arms[1].rotation.z = 0
            entry.head.rotation.y = Math.sin(elapsed * 0.7 + entry.phase) * 0.22
          } else {
            entry.arms[0].rotation.z = 0
            entry.arms[1].rotation.z = 0
          }
        }
      }
    },
    updatePresences,
    navigationState: npcId => entries.get(npcId)?.navigationState ?? null,
    currentRoomId: npcId => entries.get(npcId)?.currentRoomId ?? null,
    meshes: () => [...entries.entries()].map(([npcId, entry]) => ({ npcId, mesh: entry.mesh })),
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
