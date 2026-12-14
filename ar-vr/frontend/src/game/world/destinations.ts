/**
 * Persistent-world destination sites (Priority 1).
 *
 * Pure layout data for the 24 catalogue destinations: where each one fronts
 * onto the navigable city streets (the Lane, East/West Avenues and North
 * Avenue), where the player walks in, where they come back out, and which
 * world-space interior cell it streams into. No THREE/React here — the
 * district builder (district.ts) renders these sites and WorldCanvas streams
 * the interiors, so tests can prove every destination has exactly one
 * reachable entrance and one non-overlapping cell.
 *
 * City ground plan (x east, z south-negative = "down the Lane"):
 *   - The Lane runs north-south at x=0 (home at its north end, Studio 12 at
 *     its south end) exactly as built in scene.ts/neighbourhood.ts.
 *   - East Avenue (road centre x=24) and West Avenue (x=-24) run parallel,
 *     joined to the Lane by connector streets at z=-24 and to each other by
 *     North Avenue (road centre z=-52).
 *   - Each destination_owns a shallow street facade on its lot: a real door
 *     gap in a collided front wall, a sign, and a lobby. Crossing the lobby
 *     streams the destination's full interior (lib/venues3d blueprint) into
 *     its cell; the exit gap in the venue shell returns the player to the
 *     exact street return spot recorded here. Cells sit on a far grid
 *     (x>=400) so only the active interior is ever loaded.
 */

import { DESTINATIONS, findDestination, type DestinationCategory } from '../../lib/worldDestinations'

export interface Vec2 { x: number; z: number }

/** Unit vector pointing OUT of the building toward the street. */
export interface Outward { x: number; z: number }

export interface DestinationSite {
  destinationId: string
  name: string
  category: DestinationCategory
  /** Door centre on the facade front line (street side). */
  entrance: Vec2
  /** Outward normal toward the street. */
  outward: Outward
  /** Where the player reappears on exit: just outside the door, facing the street. */
  returnSpot: Vec2 & { yaw: number }
  /** Point inside the lobby that triggers the streamed interior. */
  lobbyPoint: Vec2
  /** World-space origin of this destination's interior cell. */
  cellOrigin: Vec2
}

/** Walkable/drivable rectangle of the city district (streets + pavements). */
export const CITY_BOUNDS = { minX: -35, maxX: 35, minZ: -64, maxZ: 17 }

/** Facade door gap width (metres) and lobby depth behind the front line. */
export const DOOR_GAP = 2.4
export const LOBBY_DEPTH = 4.4
export const FACADE_WIDTH = 10.4
export const FACADE_HEIGHT = 5.2

/** Interior cells: a far grid so only one venue is loaded at a time. */
export const CELL_GRID_ORIGIN = { x: 400, z: 240 }
export const CELL_PITCH = 46
export const CELL_COLUMNS = 5

export function cellOriginForIndex(index: number): Vec2 {
  const i = Math.max(0, Math.floor(index))
  return {
    x: CELL_GRID_ORIGIN.x + (i % CELL_COLUMNS) * CELL_PITCH,
    z: CELL_GRID_ORIGIN.z - Math.floor(i / CELL_COLUMNS) * CELL_PITCH,
  }
}

/** Yaw whose forward (-sin yaw, -cos yaw) equals `dir`. */
export function yawFacing(dir: Vec2): number {
  return Math.atan2(-dir.x, -dir.z)
}

interface SiteSpec {
  destinationId: string
  entrance: Vec2
  outward: Outward
}

const EAST: Outward = { x: 1, z: 0 }
const WEST: Outward = { x: -1, z: 0 }
const NORTH: Outward = { x: 0, z: -1 }
const SOUTH: Outward = { x: 0, z: 1 }

/**
 * The 24 street sites, grouped by district quarter so walking the city feels
 * zoned: commercial on East Avenue's east side, food/leisure on its west
 * side, residential on West Avenue, cultural along North Avenue, and the
 * Museum re-fronting the old west Lane lot at z=-12.
 */
const SITE_SPECS: readonly SiteSpec[] = [
  // The Lane: the Museum takes the former solid west lot at z=-12.
  { destinationId: 'orvyne-museum', entrance: { x: -8.7, z: -12 }, outward: EAST },
  // East Avenue, east side (fronts face west onto the avenue): commercial.
  { destinationId: 'luxury-shopping-avenue', entrance: { x: 29.4, z: 2 }, outward: WEST },
  { destinationId: 'jewellery-district', entrance: { x: 29.4, z: -10 }, outward: WEST },
  { destinationId: 'furniture-market', entrance: { x: 29.4, z: -34 }, outward: WEST },
  { destinationId: 'technology-centre', entrance: { x: 29.4, z: -46 }, outward: WEST },
  // East Avenue, west side (fronts face east onto the avenue): food & leisure.
  { destinationId: 'food-markets', entrance: { x: 18.6, z: 2 }, outward: EAST },
  { destinationId: 'entertainment-complex', entrance: { x: 18.6, z: -10 }, outward: EAST },
  { destinationId: 'libraries-bookstores', entrance: { x: 18.6, z: -34 }, outward: EAST },
  { destinationId: 'wellness-centre', entrance: { x: 18.6, z: -46 }, outward: EAST },
  // West Avenue, east side (fronts face west onto the avenue): residential.
  { destinationId: 'luxury-residences', entrance: { x: -18.6, z: 2 }, outward: WEST },
  { destinationId: 'apartment-towers', entrance: { x: -18.6, z: -10 }, outward: WEST },
  { destinationId: 'waterfront-residences', entrance: { x: -18.6, z: -34 }, outward: WEST },
  { destinationId: 'mountain-retreats', entrance: { x: -18.6, z: -46 }, outward: WEST },
  // West Avenue, west side (fronts face east onto the avenue): retreats.
  { destinationId: 'countryside-villas', entrance: { x: -29.4, z: 2 }, outward: EAST },
  { destinationId: 'orvyne-beach', entrance: { x: -29.4, z: -10 }, outward: EAST },
  { destinationId: 'island-getaway', entrance: { x: -29.4, z: -34 }, outward: EAST },
  { destinationId: 'botanical-gardens', entrance: { x: -29.4, z: -46 }, outward: EAST },
  // North Avenue, north side (fronts face south onto the avenue): cultural.
  { destinationId: 'art-galleries', entrance: { x: -18, z: -57.4 }, outward: SOUTH },
  { destinationId: 'historical-quarter', entrance: { x: -6, z: -57.4 }, outward: SOUTH },
  { destinationId: 'concert-venues', entrance: { x: 6, z: -57.4 }, outward: SOUTH },
  { destinationId: 'theatres', entrance: { x: 18, z: -57.4 }, outward: SOUTH },
  // The outer avenue z=-22 slots (opposite the connector mouths) and the
  // single south-side North Avenue site over Studio Green. (A full south
  // row would collide with the avenue corner buildings; the Green keeps
  // the rest of that frontage as open plaza lawn.)
  { destinationId: 'theme-parks', entrance: { x: 29.4, z: -22 }, outward: WEST },
  { destinationId: 'sports-complex', entrance: { x: -29.4, z: -22 }, outward: EAST },
  { destinationId: 'cultural-festivals', entrance: { x: 0, z: -46.6 }, outward: NORTH },
]

function buildSite(spec: SiteSpec, index: number): DestinationSite {
  const destination = findDestination(spec.destinationId)
  if (!destination) throw new Error(`Unknown destination for site: ${spec.destinationId}`)
  const into = { x: -spec.outward.x, z: -spec.outward.z }
  return {
    destinationId: spec.destinationId,
    name: destination.name,
    category: destination.category,
    entrance: { ...spec.entrance },
    outward: { ...spec.outward },
    returnSpot: {
      x: spec.entrance.x + spec.outward.x * 1.7,
      z: spec.entrance.z + spec.outward.z * 1.7,
      yaw: yawFacing(spec.outward),
    },
    lobbyPoint: {
      x: spec.entrance.x + into.x * 2.7,
      z: spec.entrance.z + into.z * 2.7,
    },
    cellOrigin: cellOriginForIndex(index),
  }
}

export const DESTINATION_SITES: readonly DestinationSite[] = SITE_SPECS.map(buildSite)

const SITE_INDEX = new Map(DESTINATION_SITES.map(site => [site.destinationId, site]))

export function siteForDestination(destinationId: string): DestinationSite | undefined {
  return SITE_INDEX.get(destinationId)
}

/** Every catalogue destination has a site (and vice versa). */
export function sitesCoverCatalogue(): boolean {
  if (DESTINATION_SITES.length !== DESTINATIONS.length) return false
  return DESTINATIONS.every(destination => SITE_INDEX.has(destination.id))
}

export function localToWorld(site: DestinationSite, local: Vec2): Vec2 {
  return { x: site.cellOrigin.x + local.x, z: site.cellOrigin.z + local.z }
}

export function worldToLocal(site: DestinationSite, world: Vec2): Vec2 {
  return { x: world.x - site.cellOrigin.x, z: world.z - site.cellOrigin.z }
}

/** World-space walk bounds of a streamed interior cell. */
export function venueWorldBounds(
  site: DestinationSite,
  size: { width: number; depth: number },
): { minX: number; maxX: number; minZ: number; maxZ: number } {
  const margin = 1.2
  return {
    minX: site.cellOrigin.x - size.width / 2 - margin,
    maxX: site.cellOrigin.x + size.width / 2 + margin,
    minZ: site.cellOrigin.z - size.depth / 2 - margin,
    maxZ: site.cellOrigin.z + size.depth / 2 + margin,
  }
}

/** Nearest site entrance within `radius` metres of a street position, if any. */
export function siteNearEntrance(
  x: number,
  z: number,
  radius = 2.6,
  sites: readonly DestinationSite[] = DESTINATION_SITES,
): DestinationSite | null {
  let best: DestinationSite | null = null
  let bestDist = radius
  for (const site of sites) {
    const d = Math.hypot(x - site.entrance.x, z - site.entrance.z)
    if (d < bestDist) { best = site; bestDist = d }
  }
  return best
}

/** Whether a street position is inside a site's lobby trigger. */
export function insideLobby(site: DestinationSite, x: number, z: number): boolean {
  return Math.hypot(x - site.lobbyPoint.x, z - site.lobbyPoint.z) <= 1.5
}
