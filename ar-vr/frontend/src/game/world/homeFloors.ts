import type { HomeFloor, HomeVerticalLink, HomeFurnitureItem } from '../state/types'
import type { PlatformBox } from './platforms'
import { planToWorld } from './props'

/**
 * Multi-floor home geometry (single source of truth = the gateway plan):
 * floors + stairs/elevator links saved by the BATISSE-style editor are the
 * same data this module turns into standable platforms (slabs with stair
 * wells cut out, ascending stair steps) and furniture heights. The rules
 * mirror the gateway `validate_floors`/`validate_vertical_links` in
 * `home_build.py`; anything malformed degrades to the single ground floor
 * rather than breaking the render loop.
 */

export const DEFAULT_HOME_FLOORS: readonly HomeFloor[] = [
  { id: 'floor-0', label: 'Ground floor', elevation: 0, height: 3 },
]

export const MAX_HOME_FLOORS = 4
/** Rise per stair tread: inside platforms.ts STEP_UP (0.45) so walking up works. */
export const STAIR_STEP_RISE = 0.4
export const STAIR_TREAD = 0.3
export const STAIR_WIDTH = 1.0
/** Minimum horizontal distance a player must travel vertically between floor level changes. */
export const STAIR_MIN_RUN = 2.0

export function normalizeFloors(floors: readonly HomeFloor[] | undefined | null): HomeFloor[] {
  if (!floors?.length) return DEFAULT_HOME_FLOORS.map(floor => ({ ...floor }))
  const cleaned: HomeFloor[] = []
  const seen = new Set<string>()
  let previous: number | null = null
  for (const [index, floor] of floors.entries()) {
    if (!floor || typeof floor.id !== 'string' || !floor.id || seen.has(floor.id)) return DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
    const elevation = Number(floor.elevation)
    const height = Number(floor.height)
    if (!Number.isFinite(elevation) || !Number.isFinite(height)) return DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
    if (index === 0 && Math.abs(elevation) > 0.01) return DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
    if (previous !== null && elevation < previous + 2.4) return DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
    if (height < 2.4 || height > 4.5) return DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
    seen.add(floor.id)
    cleaned.push({ id: floor.id, label: floor.label || `Floor ${index + 1}`, elevation, height })
    previous = elevation
  }
  return cleaned.length && cleaned.length <= MAX_HOME_FLOORS ? cleaned : DEFAULT_HOME_FLOORS.map(f => ({ ...f }))
}

export function floorElevation(floors: readonly HomeFloor[] | undefined | null, floorId?: string | null): number {
  const list = normalizeFloors(floors)
  const floor = list.find(entry => entry.id === floorId)
  return floor ? floor.elevation : list[0].elevation
}

export function roomFloorId(
  rooms: readonly { id: string; floor_id?: string }[] | undefined | null,
  roomId: string | undefined | null,
  floors: readonly HomeFloor[] | undefined | null,
): string {
  const list = normalizeFloors(floors)
  const room = rooms?.find(entry => entry.id === roomId)
  return room?.floor_id && list.some(floor => floor.id === room.floor_id) ? room.floor_id : list[0].id
}

/** Standing height (world y) for a placed furniture piece. */
export function furnitureFloorY(
  item: Pick<HomeFurnitureItem, 'room_id' | 'floor_id'>,
  rooms: readonly { id: string; floor_id?: string }[] | undefined | null,
  floors: readonly HomeFloor[] | undefined | null,
): number {
  const floorId = item.floor_id ?? roomFloorId(rooms, item.room_id, floors)
  return floorElevation(floors, floorId)
}

/** Check if a furniture placement at (x,z) with given radius would intersect stairs or elevator wells. */
export function furnitureIntersectsWell(
  x: number,
  z: number,
  radius: number,
  floors: readonly HomeFloor[] | undefined | null,
  links: readonly HomeVerticalLink[] | undefined | null,
): boolean {
  const list = normalizeFloors(floors)
  if (!list.length) return false
  // Check elevator wells
  if (links) {
    for (const link of links) {
      if (link.kind !== 'elevator') continue
      const well = linkWellRect(link, list)
      if (!well) continue
      const dx = Math.max(well.minX - x, 0, x - well.maxX)
      const dz = Math.max(well.minZ - z, 0, z - well.maxZ)
      if (dx * dx + dz * dz < radius * radius) return true
    }
  }
  // Check stair wells
  if (links) {
    for (const link of links) {
      if (link.kind !== 'stairs') continue
      const well = linkWellRect(link, list)
      if (!well) continue
      const dx = Math.max(well.minX - x, 0, x - well.maxX)
      const dz = Math.max(well.minZ - z, 0, z - well.maxZ)
      if (dx * dx + dz * dz < radius * radius) return true
    }
  }
  return false
}

interface Rect { minX: number; maxX: number; minZ: number; maxZ: number }

function planRect(x0: number, z0: number, x1: number, z1: number): Rect {
  const a = planToWorld(x0, z0)
  const b = planToWorld(x1, z1)
  return {
    minX: Math.min(a.x, b.x), maxX: Math.max(a.x, b.x),
    minZ: Math.min(a.z, b.z), maxZ: Math.max(a.z, b.z),
  }
}

/** Subtract `well` from every rect, returning the remaining pieces. */
function subtractRect(rects: readonly Rect[], well: Rect): Rect[] {
  const out: Rect[] = []
  for (const rect of rects) {
    if (well.maxX <= rect.minX || well.minX >= rect.maxX || well.maxZ <= rect.minZ || well.minZ >= rect.maxZ) {
      out.push(rect)
      continue
    }
    if (well.minX > rect.minX) out.push({ ...rect, maxX: well.minX })
    if (well.maxX < rect.maxX) out.push({ ...rect, minX: well.maxX })
    const midMinX = Math.max(rect.minX, well.minX)
    const midMaxX = Math.min(rect.maxX, well.maxX)
    if (well.minZ > rect.minZ) out.push({ minX: midMinX, maxX: midMaxX, minZ: rect.minZ, maxZ: well.minZ })
    if (well.maxZ < rect.maxZ) out.push({ minX: midMinX, maxX: midMaxX, minZ: well.maxZ, maxZ: rect.maxZ })
  }
  return out.filter(rect => rect.maxX - rect.minX > 0.01 && rect.maxZ - rect.minZ > 0.01)
}

function stairRunLength(rise: number): number {
  const steps = Math.max(1, Math.ceil(rise / STAIR_STEP_RISE))
  return steps * STAIR_TREAD
}

/** Ascending tread platforms for one stairs link (plan +x run from link.x). */
export function stairPlatformBoxes(link: HomeVerticalLink, floors: readonly HomeFloor[]): PlatformBox[] {
  const from = floors.find(floor => floor.id === link.from_floor)
  const to = floors.find(floor => floor.id === link.to_floor)
  if (!from || !to || to.elevation <= from.elevation) return []
  const rise = to.elevation - from.elevation
  const steps = Math.max(1, Math.ceil(rise / STAIR_STEP_RISE))
  const boxes: PlatformBox[] = []
  for (let i = 0; i < steps; i++) {
    const rect = planRect(link.x + i * STAIR_TREAD, link.z - STAIR_WIDTH / 2, link.x + (i + 1) * STAIR_TREAD, link.z + STAIR_WIDTH / 2)
    boxes.push({
      id: `${link.id}-step-${i}`,
      ...rect,
      topY: from.elevation + ((i + 1) * rise) / steps,
    })
  }
  return boxes
}

/** Well rect (world) a vertical link cuts through the upper floor slab. */
export function linkWellRect(link: HomeVerticalLink, floors: readonly HomeFloor[]): Rect | null {
  const from = floors.find(floor => floor.id === link.from_floor)
  const to = floors.find(floor => floor.id === link.to_floor)
  if (!from || !to) return null
  if (link.kind === 'elevator') return planRect(link.x - 0.6, link.z - 0.6, link.x + 0.6, link.z + 0.6)
  const run = stairRunLength(to.elevation - from.elevation)
  return planRect(link.x, link.z - STAIR_WIDTH / 2 - 0.1, link.x + run, link.z + STAIR_WIDTH / 2 + 0.1)
}

/** Floor selection for elevator travel. Returns the target floor id given a player position. */
export function elevatorTargetFloor(
  floors: readonly HomeFloor[] | undefined | null,
  links: readonly HomeVerticalLink[] | undefined | null,
  playerX: number,
  playerZ: number,
): string | null {
  const list = normalizeFloors(floors)
  if (!list.length) return null
  // Find the closest floor below the player
  let nearestFloor: HomeFloor | null = null
  let nearestDist = Infinity
  for (const floor of list) {
    const worldCenter = planRect(5, 0, 6, 8) // approximate
    const dist = Math.hypot(playerX - worldCenter.minX, playerZ - worldCenter.minZ)
    if (dist < nearestDist) {
      nearestDist = dist
      nearestFloor = floor
    }
  }
  // Check if player is near an elevator link
  if (links) {
    for (const link of links) {
      const from = list.find(f => f.id === link.from_floor)
      const to = list.find(f => f.id === link.to_floor)
      if (!from || !to) continue
      // Simple distance check to elevator position
      const elevatorDist = Math.hypot(playerX - link.x, playerZ - link.z)
      if (elevatorDist < 3.0) {
        // Player is near elevator: return the other floor
        return link.from_floor === nearestFloor?.id ? link.to_floor : link.from_floor
      }
    }
  }
  // Return the nearest floor
  return nearestFloor?.id || list[0].id
}

/** Standable slab rects per upper floor, with stair/elevator wells cut out. */
export function floorSlabBoxes(
  floors: readonly HomeFloor[] | undefined | null,
  links: readonly HomeVerticalLink[] | undefined | null,
): PlatformBox[] {
  const list = normalizeFloors(floors)
  const boxes: PlatformBox[] = []
  for (const floor of list.slice(1)) {
    let rects: Rect[] = [planRect(0, 0, 10, 8)]
    for (const link of links ?? []) {
      if (link.to_floor !== floor.id) continue
      const well = linkWellRect(link, list)
      if (well) rects = subtractRect(rects, well)
    }
    rects.forEach((rect, index) => {
      boxes.push({ id: `${floor.id}-slab-${index}`, ...rect, topY: floor.elevation })
    })
  }
  return boxes
}

/** Every home-floor platform (slabs + stair treads + elevator landing). */
export function homeFloorPlatforms(
  floors: readonly HomeFloor[] | undefined | null,
  links: readonly HomeVerticalLink[] | undefined | null,
): PlatformBox[] {
  const list = normalizeFloors(floors)
  const boxes = floorSlabBoxes(list, links)
  for (const link of links ?? []) {
    if (link.kind === 'stairs') {
      boxes.push(...stairPlatformBoxes(link, list))
    } else {
      const to = list.find(floor => floor.id === link.to_floor)
      if (to) boxes.push({ id: `${link.id}-landing`, ...planRect(link.x - 0.6, link.z - 0.6, link.x + 0.6, link.z + 0.6), topY: to.elevation })
    }
  }
  return boxes
}

export interface StairMeshStep { rect: Rect; baseY: number; topY: number }

/** Mesh steps for rendering a staircase (solid treads from the lower floor). */
export function stairMeshSteps(link: HomeVerticalLink, floors: readonly HomeFloor[]): StairMeshStep[] {
  const boxes = stairPlatformBoxes(link, floors)
  const from = floors.find(floor => floor.id === link.from_floor)
  return boxes.map(box => ({
    rect: { minX: box.minX, maxX: box.maxX, minZ: box.minZ, maxZ: box.maxZ },
    baseY: from?.elevation ?? 0,
    topY: box.topY,
  }))
}
