/**
 * Persistent-world destination sites (Priority 1).
 *
 * Pure layout data for the 24 catalogue destinations: where each one fronts
 * onto the navigable city streets (the Lane, East/West Avenues and North
 * Avenue), where the player walks in, where they come back out, and where its
 * full interior physically stands behind that lot. No THREE/React here — the
 * district builder (district.ts) renders these sites and WorldCanvas streams
 * the interiors, so tests can prove every destination has exactly one
 * reachable entrance and that its room is placed at the real lot rather than
 * in a disconnected cell.
 *
 * City ground plan (x east, z south-negative = "down the Lane"):
 *   - The Lane runs north-south at x=0 (home at its north end, Studio 12 at
 *     its south end) exactly as built in scene.ts/neighbourhood.ts.
 *   - East Avenue (road centre x=48) and West Avenue (x=-48) run parallel,
 *     joined to the Lane by connector streets at z=-24 and to each other by
 *     North Avenue (road centre z=-84). The avenues sit far enough from the
 *     Lane (and from each other) that every destination lot — facade, lobby
 *     and the full interior behind it — fits between its frontage and the
 *     next street without overlapping permanent city geometry. That is what
 *     makes street-to-interior traversal continuous: the active interior is
 *     built in place on approach, the street stays rendered, and the player
 *     walks through the real door gap (no teleport, no fade, no city hiding).
 *   - Each destination owns a street facade on its lot: a real door gap in a
 *     collided front wall, a sign, and a lobby. The destination's full
 *     interior (lib/venues3d blueprint) stands directly behind that facade,
 *     rotated to face the street; only the nearest room is built at a time.
 */

import { DESTINATIONS, findDestination, type DestinationCategory } from '../../lib/worldDestinations'
import type { DestinationKind } from '../../world/destinationRegistry'

export interface Vec2 { x: number; z: number }

/** Unit vector pointing OUT of the building toward the street. */
export interface Outward { x: number; z: number }

export interface DestinationSite {
  destinationId: string
  name: string
  category: DestinationCategory
  /** Physical kind from the destination registry: interior, exterior or home. */
  kind: DestinationKind
  /** Door centre on the facade front line (street side). */
  entrance: Vec2
  /** Outward normal toward the street. */
  outward: Outward
  /** Where the player reappears on exit: just outside the door, facing the street. */
  returnSpot: Vec2 & { yaw: number }
  /** Point just inside the lobby, at the room threshold that triggers streaming. */
  lobbyPoint: Vec2
}

/** Where a venue body sits in world space so its front wall meets its lot. */
export interface VenuePlacement {
  x: number
  y: number
  z: number
  /** Yaw that turns the venue's local +z entrance toward the street. */
  yaw: number
}

/** Walkable/drivable rectangle of the city district streets (roads, pavements
 *  and every facade front line). Venue lots extend beyond it; while a venue
 *  is built the active bounds are the union of this rect and the venue's own
 *  lot rect (see `unionBounds`), so walking in/out never teleports.
 *  maxZ 21.5 includes the starter house backyard + roof dressing (R2 B1:
 *  the roof back strip and chest sit at z≈19–21). */
export const CITY_BOUNDS = { minX: -62, maxX: 62, minZ: -96, maxZ: 21.5 }

/** Build a venue when the player gets this close to its entrance (metres). */
export const VENUE_PREFETCH_RADIUS = 18
/** Dispose a built venue when the player is this far from its entrance and outside it. */
export const VENUE_DISPOSE_RADIUS = 30

export interface WorldBounds { minX: number; maxX: number; minZ: number; maxZ: number }

/** Smallest rectangle containing both rects (continuous street+lot bounds). */
export function unionBounds(a: WorldBounds, b: WorldBounds): WorldBounds {
  return {
    minX: Math.min(a.minX, b.minX), maxX: Math.max(a.maxX, b.maxX),
    minZ: Math.min(a.minZ, b.minZ), maxZ: Math.max(a.maxZ, b.maxZ),
  }
}

/**
 * Whether a world position is inside a venue's room volume (not the lobby,
 * not the yard beside the building). Local +z is the entrance side, so the
 * front wall is at +depth/2: crossing that plane inside the width is the
 * street→interior transition.
 */
export function isInsideVenueRoom(
  site: DestinationSite,
  size: { width: number; depth: number },
  world: Vec2,
): boolean {
  const local = worldToLocal(site, size, world)
  return Math.abs(local.x) <= size.width / 2
    && local.z <= size.depth / 2
    && local.z >= -size.depth / 2
}

/** Facade door gap width (metres) and lobby depth behind the front line. */
export const DOOR_GAP = 2.4
export const LOBBY_DEPTH = 4.4
export const FACADE_WIDTH = 10.4
export const FACADE_HEIGHT = 5.2

/**
 * Distance from the street front line to the venue's own front wall. The
 * lobby is exactly this deep, so the streamed room's entrance gap lines up
 * with the back of the lobby instead of sitting in a far cell.
 */
export const VENUE_LOT_FRONT_GAP = LOBBY_DEPTH

/**
 * Small lift so the venue floor (top at local y=0) clears the street slabs
 * (tops at y≈0.12) without creating a visible threshold step.
 */
export const VENUE_LOT_Y = 0.14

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
  // The Lane: the Museum takes the former solid west lot. Its entrance sits
  // at z=-16.5 so the room (18 m wide, z -25.5..-7.5) clears the boutique's
  // back wall and trial-room partition (z >= -6.5) entirely.
  { destinationId: 'orvyne-museum', entrance: { x: -8.7, z: -16.5 }, outward: EAST },
  // East Avenue (centre x=48), east side (fronts face west): commercial.
  { destinationId: 'luxury-shopping-avenue', entrance: { x: 53.4, z: 2 }, outward: WEST },
  { destinationId: 'jewellery-district', entrance: { x: 53.4, z: -10 }, outward: WEST },
  { destinationId: 'theme-parks', entrance: { x: 53.4, z: -22 }, outward: WEST },
  { destinationId: 'furniture-market', entrance: { x: 53.4, z: -34 }, outward: WEST },
  { destinationId: 'technology-centre', entrance: { x: 53.4, z: -46 }, outward: WEST },
  // East Avenue, west side (fronts face east onto the avenue): food & leisure.
  // The block between the Lane frontage (x≈13.9) and these facades (x=42.6)
  // is ~29 m deep — enough for the deepest interior (24 m) plus its lobby.
  { destinationId: 'food-markets', entrance: { x: 42.6, z: 2 }, outward: EAST },
  { destinationId: 'entertainment-complex', entrance: { x: 42.6, z: -10 }, outward: EAST },
  { destinationId: 'libraries-bookstores', entrance: { x: 42.6, z: -34 }, outward: EAST },
  { destinationId: 'wellness-centre', entrance: { x: 42.6, z: -46 }, outward: EAST },
  // West Avenue (centre x=-48), east side (fronts face west): residential.
  { destinationId: 'luxury-residences', entrance: { x: -42.6, z: 2 }, outward: WEST },
  { destinationId: 'apartment-towers', entrance: { x: -42.6, z: -10 }, outward: WEST },
  { destinationId: 'waterfront-residences', entrance: { x: -42.6, z: -34 }, outward: WEST },
  { destinationId: 'mountain-retreats', entrance: { x: -42.6, z: -46 }, outward: WEST },
  // West Avenue, west side (fronts face east onto the avenue): retreats.
  { destinationId: 'countryside-villas', entrance: { x: -53.4, z: 2 }, outward: EAST },
  { destinationId: 'orvyne-beach', entrance: { x: -53.4, z: -10 }, outward: EAST },
  { destinationId: 'sports-complex', entrance: { x: -53.4, z: -22 }, outward: EAST },
  { destinationId: 'island-getaway', entrance: { x: -53.4, z: -34 }, outward: EAST },
  { destinationId: 'botanical-gardens', entrance: { x: -53.4, z: -46 }, outward: EAST },
  // North Avenue (centre z=-84), north side (fronts face south): cultural.
  // Lots extend north past the avenue; no permanent geometry stands there.
  { destinationId: 'art-galleries', entrance: { x: -18, z: -89.4 }, outward: SOUTH },
  { destinationId: 'historical-quarter', entrance: { x: -6, z: -89.4 }, outward: SOUTH },
  { destinationId: 'concert-venues', entrance: { x: 6, z: -89.4 }, outward: SOUTH },
  { destinationId: 'theatres', entrance: { x: 18, z: -89.4 }, outward: SOUTH },
  // North Avenue, south side: the festivals site faces north onto the avenue.
  // Its lot runs south to z≈-50, clear of Studio Green (z -46.5..-33.5) and
  // of the connector street (z=-24).
  { destinationId: 'cultural-festivals', entrance: { x: 0, z: -78.6 }, outward: NORTH },
]

function buildSite(spec: SiteSpec): DestinationSite {
  const destination = findDestination(spec.destinationId)
  if (!destination) throw new Error(`Unknown destination for site: ${spec.destinationId}`)
  const into = { x: -spec.outward.x, z: -spec.outward.z }
  const kind: DestinationKind = destination.id === 'home' || destination.id === 'orvyne-home'
    ? 'home'
    : destination.indoor ? 'interior' : 'exterior'
  return {
    destinationId: spec.destinationId,
    name: destination.name,
    category: destination.category,
    kind,
    entrance: { ...spec.entrance },
    outward: { ...spec.outward },
    returnSpot: {
      x: spec.entrance.x + spec.outward.x * 1.7,
      z: spec.entrance.z + spec.outward.z * 1.7,
      yaw: yawFacing(spec.outward),
    },
    lobbyPoint: {
      x: spec.entrance.x + into.x * (VENUE_LOT_FRONT_GAP - 0.5),
      z: spec.entrance.z + into.z * (VENUE_LOT_FRONT_GAP - 0.5),
    },
  }
}

export const DESTINATION_SITES: readonly DestinationSite[] = SITE_SPECS.map(buildSite)

const SITE_INDEX = new Map(DESTINATION_SITES.map(site => [site.destinationId, site]))

export function siteForDestination(destinationId: string): DestinationSite | undefined {
  return SITE_INDEX.get(destinationId)
}

/** Stable dynamic id for a creator venue (registry-safe slug). */
export function dynamicDestinationId(creationId: string): string {
  const slug = creationId.toLowerCase().replace(/^cr[_-]/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
  return `cr-${slug || 'venue'}`
}

/**
 * Street slots for creator venues: the six spare south-avenue lots plus
 * the six spare avenue gaps between catalogue entrances (z=-16/-28/-40
 * on both avenues), all inside CITY_BOUNDS and clear of authored doors.
 * Registration assigns slots by order (see registerDynamicSite callers)
 * so the first twelve venues never collide; beyond capacity the caller
 * stops registering instead of overlapping facades.
 */
export const DYNAMIC_SLOTS: ReadonlyArray<{ x: number; z: number; outward: Outward }> = [
  { x: 30, z: -89.4, outward: SOUTH },
  { x: 42, z: -89.4, outward: SOUTH },
  { x: 54, z: -89.4, outward: SOUTH },
  { x: -30, z: -89.4, outward: SOUTH },
  { x: -42, z: -89.4, outward: SOUTH },
  { x: -54, z: -89.4, outward: SOUTH },
  { x: 53.4, z: -16, outward: WEST },
  { x: 53.4, z: -28, outward: WEST },
  { x: 53.4, z: -40, outward: WEST },
  { x: -53.4, z: -16, outward: EAST },
  { x: -53.4, z: -28, outward: EAST },
  { x: -53.4, z: -40, outward: EAST },
]

export const DYNAMIC_SLOT_COUNT = DYNAMIC_SLOTS.length

/**
 * A street site for a creator venue, on a spare street lot (no facade is
 * built for dynamic sites — travel is portal-only in this slice). The
 * interior stands behind the entrance like every catalogue venue.
 * `slotIndex` (registration order) deterministically claims a free slot;
 * without it the slot is hash-derived from the destination id.
 */
export function makeDynamicSite(
  destinationId: string,
  name: string,
  category: DestinationCategory,
  slotIndex?: number,
): DestinationSite {
  let slot: (typeof DYNAMIC_SLOTS)[number]
  if (slotIndex != null && Number.isFinite(slotIndex) && slotIndex >= 0) {
    slot = DYNAMIC_SLOTS[Math.floor(slotIndex) % DYNAMIC_SLOTS.length]
  } else {
    let hash = 0
    for (let i = 0; i < destinationId.length; i++) hash = (hash * 31 + destinationId.charCodeAt(i)) >>> 0
    slot = DYNAMIC_SLOTS[hash % DYNAMIC_SLOTS.length]
  }
  const entrance = { x: slot.x, z: slot.z }
  const outward = { ...slot.outward }
  const into = { x: -outward.x, z: -outward.z }
  return {
    destinationId,
    name,
    category,
    kind: 'interior',
    entrance,
    outward,
    returnSpot: {
      x: entrance.x + outward.x * 1.7,
      z: entrance.z + outward.z * 1.7,
      yaw: yawFacing(outward),
    },
    lobbyPoint: {
      x: entrance.x + into.x * (VENUE_LOT_FRONT_GAP - 0.5),
      z: entrance.z + into.z * (VENUE_LOT_FRONT_GAP - 0.5),
    },
  }
}

const CATALOGUE_IDS = new Set(DESTINATION_SITES.map(site => site.destinationId))
let dynamicCache: DestinationSite[] | null = null

export function registerDynamicSite(site: DestinationSite): DestinationSite {
  SITE_INDEX.set(site.destinationId, site)
  dynamicCache = null
  return site
}

/** Creator-registered sites (not part of the static catalogue streets).
 *  Cached: this runs every frame in the world loop, and the registry only
 *  changes through registerDynamicSite. */
export function dynamicSites(): DestinationSite[] {
  if (dynamicCache === null) {
    dynamicCache = [...SITE_INDEX.values()].filter(site => !CATALOGUE_IDS.has(site.destinationId))
  }
  return dynamicCache
}

/** Every catalogue destination has a site (and vice versa). */
export function sitesCoverCatalogue(): boolean {
  if (DESTINATION_SITES.length !== DESTINATIONS.length) return false
  return DESTINATIONS.every(destination => SITE_INDEX.has(destination.id))
}

/**
 * Place a venue's centre so its local front wall (at +depth/2, where the
 * entrance gap is) lands VENUE_LOT_FRONT_GAP behind the street entrance and
 * its local +z faces the street.
 */
export function venuePlacement(
  site: DestinationSite,
  size: { depth: number },
): VenuePlacement {
  const into = { x: -site.outward.x, z: -site.outward.z }
  const distance = VENUE_LOT_FRONT_GAP + size.depth / 2
  return {
    x: site.entrance.x + into.x * distance,
    y: VENUE_LOT_Y,
    z: site.entrance.z + into.z * distance,
    yaw: Math.atan2(site.outward.x, site.outward.z),
  }
}

export function localToWorld(
  site: DestinationSite,
  size: { depth: number },
  local: Vec2,
): Vec2 {
  const placement = venuePlacement(site, size)
  const cos = Math.cos(placement.yaw)
  const sin = Math.sin(placement.yaw)
  return {
    x: placement.x + local.x * cos + local.z * sin,
    z: placement.z - local.x * sin + local.z * cos,
  }
}

export function worldToLocal(
  site: DestinationSite,
  size: { depth: number },
  world: Vec2,
): Vec2 {
  const placement = venuePlacement(site, size)
  const cos = Math.cos(placement.yaw)
  const sin = Math.sin(placement.yaw)
  const dx = world.x - placement.x
  const dz = world.z - placement.z
  return {
    x: dx * cos - dz * sin,
    z: dx * sin + dz * cos,
  }
}

/** World-space walk bounds of a venue room standing at its real lot. */
export function venueWorldBounds(
  site: DestinationSite,
  size: { width: number; depth: number },
): { minX: number; maxX: number; minZ: number; maxZ: number } {
  const margin = 1.2
  const placement = venuePlacement(site, size)
  const cos = Math.abs(Math.cos(placement.yaw))
  const sin = Math.abs(Math.sin(placement.yaw))
  const halfX = (size.width / 2) * cos + (size.depth / 2) * sin + margin
  const halfZ = (size.width / 2) * sin + (size.depth / 2) * cos + margin
  return {
    minX: placement.x - halfX,
    maxX: placement.x + halfX,
    minZ: placement.z - halfZ,
    maxZ: placement.z + halfZ,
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
