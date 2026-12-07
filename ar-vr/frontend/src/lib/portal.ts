import { PLAYER_RADIUS, type WallCollider } from './collision'

export interface SpatialRoom {
  room_id: string
  room_name?: string
  room_function?: string
  polygon: [number, number][]
  center: { x: number; z: number }
  width: number
  depth: number
  floorId: string
  elevation: number
}

export interface Portal {
  id: string
  sourceId: string
  floorId: string
  elevation: number
  kind: string
  center: { x: number; z: number }
  tangent: { x: number; z: number }
  normal: { x: number; z: number }
  width: number
  halfWidth: number
  thickness: number
  sill: number
  top: number
  walkable: boolean
  transitional: boolean
  fromRoomId?: string
  toRoomId?: string
  roomIds: string[]
  needsReview: boolean
  /** Exterior room exit joined to the district graph by a real opening. */
  externalNodeId?: string
  externalSide?: -1 | 1
}

export interface WallHole {
  from: number
  to: number
  sill: number
  top: number
  openingId?: string
  kind?: string
}

export interface SpatialModel {
  rooms: SpatialRoom[]
  colliders: WallCollider[]
  portals: Portal[]
  graph: Record<string, string[]>
  wallHoles: Map<string, WallHole[]>
}

const EPS = 1e-6

const asFinite = (value: unknown, fallback = 0): number => {
  const n = Number(value)
  return Number.isFinite(n) ? n : fallback
}

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value))

const pointOnSegment = (x: number, z: number, ax: number, az: number, bx: number, bz: number): boolean => {
  const cross = (x - ax) * (bz - az) - (z - az) * (bx - ax)
  if (Math.abs(cross) > EPS) return false
  return x >= Math.min(ax, bx) - EPS && x <= Math.max(ax, bx) + EPS
    && z >= Math.min(az, bz) - EPS && z <= Math.max(az, bz) + EPS
}

export function pointInPolygon(x: number, z: number, polygon: readonly (readonly [number, number])[]): boolean {
  if (polygon.length < 3) return false
  let inside = false
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i++) {
    const [xi, zi] = polygon[i]
    const [xj, zj] = polygon[j]
    if (pointOnSegment(x, z, xi, zi, xj, zj)) return true
    const intersects = (zi > z) !== (zj > z)
      && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi
    if (intersects) inside = !inside
  }
  return inside
}

export function roomAtPolygon(
  rooms: readonly SpatialRoom[],
  x: number,
  z: number,
  preferredRoomId?: string | null,
): SpatialRoom | undefined {
  const matches = (usePolygons: boolean) => rooms.filter(room => {
    if (usePolygons && room.polygon?.length) return pointInPolygon(x, z, room.polygon)
    if (!usePolygons && room.center && room.width && room.depth) {
      return Math.abs(x - room.center.x) <= room.width / 2 + EPS * 10
        && Math.abs(z - room.center.z) <= room.depth / 2 + EPS * 10
    }
    return false
  })
  const pick = (candidates: SpatialRoom[]) => candidates.find(r => r.room_id === preferredRoomId) ?? candidates[0]
  return pick(matches(true)) ?? pick(matches(false))
}

const distanceToSegment = (x: number, z: number, ax: number, az: number, bx: number, bz: number): number => {
  const dx = bx - ax, dz = bz - az
  const lenSq = dx * dx + dz * dz
  const t = lenSq > 0 ? clamp(((x - ax) * dx + (z - az) * dz) / lenSq, 0, 1) : 0
  return Math.hypot(x - (ax + dx * t), z - (az + dz * t))
}

const resolveWall = (opening: any, walls: any[]) => {
  const byId = typeof opening.wall_id === 'string' ? walls.find(w => w.id === opening.wall_id) : undefined
  if (byId) return { wall: byId, offset: asFinite(opening.offset, NaN) }
  const px = asFinite(opening.position?.[0], NaN)
  const pz = asFinite(opening.position?.[1], NaN)
  if (!Number.isFinite(px) || !Number.isFinite(pz)) return null
  let best: { wall: any; offset: number; distance: number } | null = null
  for (const wall of walls) {
    const ax = asFinite(wall.start?.[0]), az = asFinite(wall.start?.[1])
    const bx = asFinite(wall.end?.[0]), bz = asFinite(wall.end?.[1])
    const distance = distanceToSegment(px, pz, ax, az, bx, bz)
    if (!best || distance < best.distance) {
      const dx = bx - ax, dz = bz - az
      const lenSq = dx * dx + dz * dz
      const offset = lenSq > 0 ? ((px - ax) * dx + (pz - az) * dz) / Math.sqrt(lenSq) : 0
      best = { wall, offset, distance }
    }
  }
  return best ? { wall: best.wall, offset: best.offset } : null
}

const solidIntervals = (holes: readonly WallHole[], length: number): Array<[number, number]> => {
  const floorHoles = holes
    .filter(h => h.sill <= 0.01 && h.to > h.from)
    .sort((a, b) => a.from - b.from)
  const intervals: Array<[number, number]> = []
  let cursor = 0
  for (const hole of floorHoles) {
    const from = clamp(hole.from, 0, length)
    const to = clamp(hole.to, 0, length)
    if (from > cursor + EPS) intervals.push([cursor, from])
    cursor = Math.max(cursor, to)
  }
  if (cursor < length - EPS) intervals.push([cursor, length])
  return intervals
}

const gapAround = (intervals: readonly [number, number][], center: number, length: number): [number, number] => {
  let left = 0
  let right = length
  for (const [start, end] of intervals) {
    if (end <= center + EPS) left = Math.max(left, end)
    if (start >= center - EPS) {
      right = Math.min(right, start)
      break
    }
  }
  return [left, right]
}

export function deriveSpatialModel(geometry: any): SpatialModel | null {
  if (!geometry || geometry.units !== 'm' || !Array.isArray(geometry.floors) || !geometry.floors.length) return null
  const rooms: SpatialRoom[] = []
  const colliders: WallCollider[] = []
  const portals: Portal[] = []
  const wallHoles = new Map<string, WallHole[]>()
  const graph: Record<string, string[]> = {}

  const link = (a?: string, b?: string) => {
    if (!a || !b || a === b) return
    if (!graph[a]) graph[a] = []
    if (!graph[b]) graph[b] = []
    if (!graph[a].includes(b)) graph[a].push(b)
    if (!graph[b].includes(a)) graph[b].push(a)
  }

  for (const floor of geometry.floors) {
    const floorId = String(floor.id ?? `floor-${floor.level ?? 0}`)
    const elevation = asFinite(floor.elevation)
    const wallHeight = asFinite(floor.wall_height, 2.7)

    for (const room of floor.rooms ?? []) {
      const polygon: [number, number][] = (room.polygon ?? [])
        .map((p: any) => [asFinite(p?.[0]), asFinite(p?.[1])] as [number, number])
        .filter((pair: [number, number]) => Number.isFinite(pair[0]) && Number.isFinite(pair[1]))
      if (polygon.length < 3) continue
      const xs = polygon.map(p => p[0]), zs = polygon.map(p => p[1])
      const minX = Math.min(...xs), maxX = Math.max(...xs)
      const minZ = Math.min(...zs), maxZ = Math.max(...zs)
      rooms.push({
        room_id: String(room.id),
        room_name: room.name,
        room_function: room.room_type,
        polygon,
        center: { x: (minX + maxX) / 2, z: (minZ + maxZ) / 2 },
        width: maxX - minX,
        depth: maxZ - minZ,
        floorId,
        elevation,
      })
    }

    const walls: any[] = floor.walls ?? []
    const floorRooms = rooms.filter(r => r.floorId === floorId)
    for (const opening of floor.openings ?? []) {
      const resolved = resolveWall(opening, walls)
      if (!resolved) continue
      const { wall, offset } = resolved
      const wallId = String(wall.id)
      const holeKey = `${floorId}:${wallId}`
      const sx = asFinite(wall.start?.[0]), sz = asFinite(wall.start?.[1])
      const ex = asFinite(wall.end?.[0]), ez = asFinite(wall.end?.[1])
      const length = Math.hypot(ex - sx, ez - sz)
      if (length <= EPS) continue
      const along = Number.isFinite(offset) ? clamp(offset, 0, length)
        : clamp(((asFinite(opening.position?.[0]) - sx) * (ex - sx) + (asFinite(opening.position?.[1]) - sz) * (ez - sz)) / length, 0, length)
      const width = asFinite(opening.width)
      if (width <= EPS) continue
      const from = clamp(along - width / 2, 0, length)
      const to = clamp(along + width / 2, 0, length)
      const sill = asFinite(opening.sill_height)
      const top = Math.min(wallHeight, sill + asFinite(opening.height, wallHeight))
      const holes = wallHoles.get(holeKey) ?? []
      holes.push({ from, to, sill, top, openingId: String(opening.id ?? ''), kind: String(opening.type ?? '') })
      wallHoles.set(holeKey, holes)
    }

    for (const wall of walls) {
      const holeKey = `${floorId}:${String(wall.id)}`
      const sx = asFinite(wall.start?.[0]), sz = asFinite(wall.start?.[1])
      const ex = asFinite(wall.end?.[0]), ez = asFinite(wall.end?.[1])
      const length = Math.hypot(ex - sx, ez - sz)
      if (length <= EPS) continue
      const thickness = asFinite(wall.thickness, 0.15)
      const wallH = asFinite(wall.height, wallHeight)
      for (const [start, end] of solidIntervals(wallHoles.get(holeKey) ?? [], length)) {
        if (end - start < 0.01) continue
        colliders.push({
          ax: sx + ((ex - sx) * start) / length,
          az: sz + ((ez - sz) * start) / length,
          bx: sx + ((ex - sx) * end) / length,
          bz: sz + ((ez - sz) * end) / length,
          r: thickness / 2,
        })
      }
    }

    for (const opening of floor.openings ?? []) {
      const resolved = resolveWall(opening, walls)
      if (!resolved) continue
      const { wall, offset } = resolved
      const holeKey = `${floorId}:${String(wall.id)}`
      const sx = asFinite(wall.start?.[0]), sz = asFinite(wall.start?.[1])
      const ex = asFinite(wall.end?.[0]), ez = asFinite(wall.end?.[1])
      const length = Math.hypot(ex - sx, ez - sz)
      if (length <= EPS) continue
      const along = Number.isFinite(offset) ? clamp(offset, 0, length)
        : clamp(((asFinite(opening.position?.[0]) - sx) * (ex - sx) + (asFinite(opening.position?.[1]) - sz) * (ez - sz)) / length, 0, length)
      const rawWidth = Math.max(0, Math.min(length, along + asFinite(opening.width) / 2)
        - Math.max(0, along - asFinite(opening.width) / 2))
      const sill = asFinite(opening.sill_height)
      const top = Math.min(asFinite(wall.height, wallHeight), sill + asFinite(opening.height, wallHeight))
      const thickness = asFinite(wall.thickness, 0.15)
      const tangent = { x: (ex - sx) / length, z: (ez - sz) / length }
      const normal = { x: -tangent.z, z: tangent.x }
      const center = { x: sx + tangent.x * along, z: sz + tangent.z * along }
      const [gapStart, gapEnd] = gapAround(solidIntervals(wallHoles.get(holeKey) ?? [], length), along, length)
      const required = 2 * (PLAYER_RADIUS + thickness / 2)
      const geometricallyWalkable = String(opening.type ?? '') !== 'window'
        && Math.abs(elevation) <= EPS
        && sill <= 0.05
        && top >= 1.8
        && rawWidth > required + EPS
        && gapEnd - gapStart > required + EPS

      const sample = Math.max(thickness / 2 + 0.05, 0.2)
      let negativeRoom = roomAtPolygon(floorRooms, center.x - normal.x * sample, center.z - normal.z * sample)
      let positiveRoom = roomAtPolygon(floorRooms, center.x + normal.x * sample, center.z + normal.z * sample)
      const roomIds: string[] = Array.isArray(wall.room_ids)
        ? wall.room_ids.map((id: any) => String(id))
        : []
      if (!negativeRoom && positiveRoom) {
        const candidate = roomIds.find(id => id !== positiveRoom!.room_id)
        negativeRoom = floorRooms.find(r => r.room_id === candidate)
      }
      if (!positiveRoom && negativeRoom) {
        const candidate = roomIds.find(id => id !== negativeRoom!.room_id)
        positiveRoom = floorRooms.find(r => r.room_id === candidate)
      }
      const externalExit = String(opening.type ?? '') === 'exterior-exit' && wall.exterior === true
      const internalRoom = negativeRoom ?? positiveRoom
      const fromRoomId = externalExit ? internalRoom?.room_id : negativeRoom?.room_id
      const toRoomId = externalExit ? undefined : positiveRoom?.room_id
      const transitional = externalExit
        ? !!internalRoom
        : !!fromRoomId && !!toRoomId && fromRoomId !== toRoomId
      const portalTransitional = geometricallyWalkable && transitional
      if (portalTransitional) link(fromRoomId, toRoomId)

      portals.push({
        id: `${floorId}:${String(opening.id ?? `opening-${portals.length + 1}`)}`,
        sourceId: String(opening.id ?? ''),
        floorId,
        elevation,
        kind: String(opening.type ?? ''),
        center,
        tangent,
        normal,
        width: rawWidth,
        halfWidth: rawWidth / 2,
        thickness,
        sill,
        top,
        walkable: geometricallyWalkable && (externalExit ? !!fromRoomId : !!fromRoomId && !!toRoomId),
        transitional: portalTransitional,
        fromRoomId,
        toRoomId,
        roomIds: externalExit ? [...new Set([...roomIds, 'district:entry'])] : roomIds,
        needsReview: opening.needs_review === true,
        externalNodeId: externalExit ? 'district:entry' : undefined,
        externalSide: externalExit ? (negativeRoom ? 1 : -1) : undefined,
      })
    }
  }

  if (!rooms.length) return null
  return { rooms, colliders, portals, graph, wallHoles }
}

export interface PortalCrossing {
  portal: Portal
  enteredRoomId: string
}

export const PORTAL_COOLDOWN_MS = 400

export function detectPortalCrossing(
  position: { x: number; z: number },
  portals: readonly Portal[],
  previous: Map<string, number>,
  now = Date.now(),
  lastCrossed: Map<string, number> = new Map(),
): PortalCrossing | null {
  for (const portal of portals) {
    if (!portal.walkable || !portal.transitional || !portal.fromRoomId || (!portal.toRoomId && !portal.externalNodeId)) continue
    const dx = position.x - portal.center.x
    const dz = position.z - portal.center.z
    const lateral = dx * portal.tangent.x + dz * portal.tangent.z
    if (Math.abs(lateral) > Math.max(0, portal.halfWidth - PLAYER_RADIUS * 0.5)) continue
    const signed = dx * portal.normal.x + dz * portal.normal.z
    const band = Math.max(portal.thickness / 2 + PLAYER_RADIUS, 0.2)
    if (Math.abs(signed) > band) continue
    const prior = previous.get(portal.id)
    if (prior === undefined || Math.abs(prior) < 0.03 || Math.abs(signed) < 0.03) continue
    if (Math.sign(prior) === Math.sign(signed)) continue
    const last = lastCrossed.get(portal.id)
    if (last !== undefined && now - last < PORTAL_COOLDOWN_MS) continue
    lastCrossed.set(portal.id, now)
    return {
      portal,
      enteredRoomId: portal.externalNodeId
        ? (Math.sign(signed) === portal.externalSide ? portal.externalNodeId : portal.fromRoomId!)
        : (signed > 0 ? portal.toRoomId! : portal.fromRoomId!),
    }
  }
  return null
}
