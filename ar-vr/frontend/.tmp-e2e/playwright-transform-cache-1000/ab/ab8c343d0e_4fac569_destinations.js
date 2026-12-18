// 64f9e674ada9ec7154bee62a61a409bf503bab4d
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

import { DESTINATIONS, findDestination } from '../../lib/worldDestinations';

/** Unit vector pointing OUT of the building toward the street. */

/** Where a venue body sits in world space so its front wall meets its lot. */

/** Walkable/drivable rectangle of the city district streets (roads, pavements
 *  and every facade front line). Venue lots extend beyond it; while a venue
 *  is built the active bounds are the union of this rect and the venue's own
 *  lot rect (see `unionBounds`), so walking in/out never teleports.
 *  maxZ 21.5 includes the starter house backyard + roof dressing (R2 B1:
 *  the roof back strip and chest sit at z≈19–21). */
export const CITY_BOUNDS = {
  minX: -62,
  maxX: 62,
  minZ: -96,
  maxZ: 21.5
};

/** Build a venue when the player gets this close to its entrance (metres). */
export const VENUE_PREFETCH_RADIUS = 18;
/** Dispose a built venue when the player is this far from its entrance and outside it. */
export const VENUE_DISPOSE_RADIUS = 30;
/** Smallest rectangle containing both rects (continuous street+lot bounds). */
export function unionBounds(a, b) {
  return {
    minX: Math.min(a.minX, b.minX),
    maxX: Math.max(a.maxX, b.maxX),
    minZ: Math.min(a.minZ, b.minZ),
    maxZ: Math.max(a.maxZ, b.maxZ)
  };
}

/**
 * Whether a world position is inside a venue's room volume (not the lobby,
 * not the yard beside the building). Local +z is the entrance side, so the
 * front wall is at +depth/2: crossing that plane inside the width is the
 * street→interior transition.
 */
export function isInsideVenueRoom(site, size, world) {
  const local = worldToLocal(site, size, world);
  return Math.abs(local.x) <= size.width / 2 && local.z <= size.depth / 2 && local.z >= -size.depth / 2;
}

/** Facade door gap width (metres) and lobby depth behind the front line. */
export const DOOR_GAP = 2.4;
export const LOBBY_DEPTH = 4.4;
export const FACADE_WIDTH = 10.4;
export const FACADE_HEIGHT = 5.2;

/**
 * Distance from the street front line to the venue's own front wall. The
 * lobby is exactly this deep, so the streamed room's entrance gap lines up
 * with the back of the lobby instead of sitting in a far cell.
 */
export const VENUE_LOT_FRONT_GAP = LOBBY_DEPTH;

/**
 * Small lift so the venue floor (top at local y=0) clears the street slabs
 * (tops at y≈0.12) without creating a visible threshold step.
 */
export const VENUE_LOT_Y = 0.14;

/** Yaw whose forward (-sin yaw, -cos yaw) equals `dir`. */
export function yawFacing(dir) {
  return Math.atan2(-dir.x, -dir.z);
}
const EAST = {
  x: 1,
  z: 0
};
const WEST = {
  x: -1,
  z: 0
};
const NORTH = {
  x: 0,
  z: -1
};
const SOUTH = {
  x: 0,
  z: 1
};

/**
 * The 24 street sites, grouped by district quarter so walking the city feels
 * zoned: commercial on East Avenue's east side, food/leisure on its west
 * side, residential on West Avenue, cultural along North Avenue, and the
 * Museum re-fronting the old west Lane lot at z=-12.
 */
const SITE_SPECS = [
// The Lane: the Museum takes the former solid west lot. Its entrance sits
// at z=-16.5 so the room (18 m wide, z -25.5..-7.5) clears the boutique's
// back wall and trial-room partition (z >= -6.5) entirely.
{
  destinationId: 'orvyne-museum',
  entrance: {
    x: -8.7,
    z: -16.5
  },
  outward: EAST
},
// East Avenue (centre x=48), east side (fronts face west): commercial.
{
  destinationId: 'luxury-shopping-avenue',
  entrance: {
    x: 53.4,
    z: 2
  },
  outward: WEST
}, {
  destinationId: 'jewellery-district',
  entrance: {
    x: 53.4,
    z: -10
  },
  outward: WEST
}, {
  destinationId: 'theme-parks',
  entrance: {
    x: 53.4,
    z: -22
  },
  outward: WEST
}, {
  destinationId: 'furniture-market',
  entrance: {
    x: 53.4,
    z: -34
  },
  outward: WEST
}, {
  destinationId: 'technology-centre',
  entrance: {
    x: 53.4,
    z: -46
  },
  outward: WEST
},
// East Avenue, west side (fronts face east onto the avenue): food & leisure.
// The block between the Lane frontage (x≈13.9) and these facades (x=42.6)
// is ~29 m deep — enough for the deepest interior (24 m) plus its lobby.
{
  destinationId: 'food-markets',
  entrance: {
    x: 42.6,
    z: 2
  },
  outward: EAST
}, {
  destinationId: 'entertainment-complex',
  entrance: {
    x: 42.6,
    z: -10
  },
  outward: EAST
}, {
  destinationId: 'libraries-bookstores',
  entrance: {
    x: 42.6,
    z: -34
  },
  outward: EAST
}, {
  destinationId: 'wellness-centre',
  entrance: {
    x: 42.6,
    z: -46
  },
  outward: EAST
},
// West Avenue (centre x=-48), east side (fronts face west): residential.
{
  destinationId: 'luxury-residences',
  entrance: {
    x: -42.6,
    z: 2
  },
  outward: WEST
}, {
  destinationId: 'apartment-towers',
  entrance: {
    x: -42.6,
    z: -10
  },
  outward: WEST
}, {
  destinationId: 'waterfront-residences',
  entrance: {
    x: -42.6,
    z: -34
  },
  outward: WEST
}, {
  destinationId: 'mountain-retreats',
  entrance: {
    x: -42.6,
    z: -46
  },
  outward: WEST
},
// West Avenue, west side (fronts face east onto the avenue): retreats.
{
  destinationId: 'countryside-villas',
  entrance: {
    x: -53.4,
    z: 2
  },
  outward: EAST
}, {
  destinationId: 'orvyne-beach',
  entrance: {
    x: -53.4,
    z: -10
  },
  outward: EAST
}, {
  destinationId: 'sports-complex',
  entrance: {
    x: -53.4,
    z: -22
  },
  outward: EAST
}, {
  destinationId: 'island-getaway',
  entrance: {
    x: -53.4,
    z: -34
  },
  outward: EAST
}, {
  destinationId: 'botanical-gardens',
  entrance: {
    x: -53.4,
    z: -46
  },
  outward: EAST
},
// North Avenue (centre z=-84), north side (fronts face south): cultural.
// Lots extend north past the avenue; no permanent geometry stands there.
{
  destinationId: 'art-galleries',
  entrance: {
    x: -18,
    z: -89.4
  },
  outward: SOUTH
}, {
  destinationId: 'historical-quarter',
  entrance: {
    x: -6,
    z: -89.4
  },
  outward: SOUTH
}, {
  destinationId: 'concert-venues',
  entrance: {
    x: 6,
    z: -89.4
  },
  outward: SOUTH
}, {
  destinationId: 'theatres',
  entrance: {
    x: 18,
    z: -89.4
  },
  outward: SOUTH
},
// North Avenue, south side: the festivals site faces north onto the avenue.
// Its lot runs south to z≈-50, clear of Studio Green (z -46.5..-33.5) and
// of the connector street (z=-24).
{
  destinationId: 'cultural-festivals',
  entrance: {
    x: 0,
    z: -78.6
  },
  outward: NORTH
}];
function buildSite(spec) {
  const destination = findDestination(spec.destinationId);
  if (!destination) throw new Error(`Unknown destination for site: ${spec.destinationId}`);
  const into = {
    x: -spec.outward.x,
    z: -spec.outward.z
  };
  return {
    destinationId: spec.destinationId,
    name: destination.name,
    category: destination.category,
    entrance: {
      ...spec.entrance
    },
    outward: {
      ...spec.outward
    },
    returnSpot: {
      x: spec.entrance.x + spec.outward.x * 1.7,
      z: spec.entrance.z + spec.outward.z * 1.7,
      yaw: yawFacing(spec.outward)
    },
    lobbyPoint: {
      x: spec.entrance.x + into.x * (VENUE_LOT_FRONT_GAP - 0.5),
      z: spec.entrance.z + into.z * (VENUE_LOT_FRONT_GAP - 0.5)
    }
  };
}
export const DESTINATION_SITES = SITE_SPECS.map(buildSite);
const SITE_INDEX = new Map(DESTINATION_SITES.map(site => [site.destinationId, site]));
export function siteForDestination(destinationId) {
  return SITE_INDEX.get(destinationId);
}

/** Stable dynamic id for a creator venue (registry-safe slug). */
export function dynamicDestinationId(creationId) {
  const slug = creationId.toLowerCase().replace(/^cr[_-]/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return `cr-${slug || 'venue'}`;
}

/**
 * Street slots for creator venues: the six spare south-avenue lots plus
 * the six spare avenue gaps between catalogue entrances (z=-16/-28/-40
 * on both avenues), all inside CITY_BOUNDS and clear of authored doors.
 * Registration assigns slots by order (see registerDynamicSite callers)
 * so the first twelve venues never collide; beyond capacity the caller
 * stops registering instead of overlapping facades.
 */
export const DYNAMIC_SLOTS = [{
  x: 30,
  z: -89.4,
  outward: SOUTH
}, {
  x: 42,
  z: -89.4,
  outward: SOUTH
}, {
  x: 54,
  z: -89.4,
  outward: SOUTH
}, {
  x: -30,
  z: -89.4,
  outward: SOUTH
}, {
  x: -42,
  z: -89.4,
  outward: SOUTH
}, {
  x: -54,
  z: -89.4,
  outward: SOUTH
}, {
  x: 53.4,
  z: -16,
  outward: WEST
}, {
  x: 53.4,
  z: -28,
  outward: WEST
}, {
  x: 53.4,
  z: -40,
  outward: WEST
}, {
  x: -53.4,
  z: -16,
  outward: EAST
}, {
  x: -53.4,
  z: -28,
  outward: EAST
}, {
  x: -53.4,
  z: -40,
  outward: EAST
}];
export const DYNAMIC_SLOT_COUNT = DYNAMIC_SLOTS.length;

/**
 * A street site for a creator venue, on a spare street lot (no facade is
 * built for dynamic sites — travel is portal-only in this slice). The
 * interior stands behind the entrance like every catalogue venue.
 * `slotIndex` (registration order) deterministically claims a free slot;
 * without it the slot is hash-derived from the destination id.
 */
export function makeDynamicSite(destinationId, name, category, slotIndex) {
  let slot = DYNAMIC_SLOTS[0];
  if (slotIndex != null && Number.isFinite(slotIndex) && slotIndex >= 0) {
    slot = DYNAMIC_SLOTS[Math.floor(slotIndex) % DYNAMIC_SLOTS.length];
  } else {
    let hash = 0;
    for (let i = 0; i < destinationId.length; i++) hash = hash * 31 + destinationId.charCodeAt(i) >>> 0;
    slot = DYNAMIC_SLOTS[hash % DYNAMIC_SLOTS.length];
  }
  const entrance = {
    x: slot.x,
    z: slot.z
  };
  const outward = {
    ...slot.outward
  };
  const into = {
    x: -outward.x,
    z: -outward.z
  };
  return {
    destinationId,
    name,
    category,
    entrance,
    outward,
    returnSpot: {
      x: entrance.x + outward.x * 1.7,
      z: entrance.z + outward.z * 1.7,
      yaw: yawFacing(outward)
    },
    lobbyPoint: {
      x: entrance.x + into.x * (VENUE_LOT_FRONT_GAP - 0.5),
      z: entrance.z + into.z * (VENUE_LOT_FRONT_GAP - 0.5)
    }
  };
}
const CATALOGUE_IDS = new Set(DESTINATION_SITES.map(site => site.destinationId));
let dynamicCache = null;
export function registerDynamicSite(site) {
  SITE_INDEX.set(site.destinationId, site);
  dynamicCache = null;
  return site;
}

/** Creator-registered sites (not part of the static catalogue streets).
 *  Cached: this runs every frame in the world loop, and the registry only
 *  changes through registerDynamicSite. */
export function dynamicSites() {
  if (dynamicCache === null) {
    dynamicCache = [...SITE_INDEX.values()].filter(site => !CATALOGUE_IDS.has(site.destinationId));
  }
  return dynamicCache;
}

/** Every catalogue destination has a site (and vice versa). */
export function sitesCoverCatalogue() {
  if (DESTINATION_SITES.length !== DESTINATIONS.length) return false;
  return DESTINATIONS.every(destination => SITE_INDEX.has(destination.id));
}

/**
 * Place a venue's centre so its local front wall (at +depth/2, where the
 * entrance gap is) lands VENUE_LOT_FRONT_GAP behind the street entrance and
 * its local +z faces the street.
 */
export function venuePlacement(site, size) {
  const into = {
    x: -site.outward.x,
    z: -site.outward.z
  };
  const distance = VENUE_LOT_FRONT_GAP + size.depth / 2;
  return {
    x: site.entrance.x + into.x * distance,
    y: VENUE_LOT_Y,
    z: site.entrance.z + into.z * distance,
    yaw: Math.atan2(site.outward.x, site.outward.z)
  };
}
export function localToWorld(site, size, local) {
  const placement = venuePlacement(site, size);
  const cos = Math.cos(placement.yaw);
  const sin = Math.sin(placement.yaw);
  return {
    x: placement.x + local.x * cos + local.z * sin,
    z: placement.z - local.x * sin + local.z * cos
  };
}
export function worldToLocal(site, size, world) {
  const placement = venuePlacement(site, size);
  const cos = Math.cos(placement.yaw);
  const sin = Math.sin(placement.yaw);
  const dx = world.x - placement.x;
  const dz = world.z - placement.z;
  return {
    x: dx * cos - dz * sin,
    z: dx * sin + dz * cos
  };
}

/** World-space walk bounds of a venue room standing at its real lot. */
export function venueWorldBounds(site, size) {
  const margin = 1.2;
  const placement = venuePlacement(site, size);
  const cos = Math.abs(Math.cos(placement.yaw));
  const sin = Math.abs(Math.sin(placement.yaw));
  const halfX = size.width / 2 * cos + size.depth / 2 * sin + margin;
  const halfZ = size.width / 2 * sin + size.depth / 2 * cos + margin;
  return {
    minX: placement.x - halfX,
    maxX: placement.x + halfX,
    minZ: placement.z - halfZ,
    maxZ: placement.z + halfZ
  };
}

/** Nearest site entrance within `radius` metres of a street position, if any. */
export function siteNearEntrance(x, z, radius = 2.6, sites = DESTINATION_SITES) {
  let best = null;
  let bestDist = radius;
  for (const site of sites) {
    const d = Math.hypot(x - site.entrance.x, z - site.entrance.z);
    if (d < bestDist) {
      best = site;
      bestDist = d;
    }
  }
  return best;
}

/** Whether a street position is inside a site's lobby trigger. */
export function insideLobby(site, x, z) {
  return Math.hypot(x - site.lobbyPoint.x, z - site.lobbyPoint.z) <= 1.5;
}
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJERVNUSU5BVElPTlMiLCJmaW5kRGVzdGluYXRpb24iLCJDSVRZX0JPVU5EUyIsIm1pblgiLCJtYXhYIiwibWluWiIsIm1heFoiLCJWRU5VRV9QUkVGRVRDSF9SQURJVVMiLCJWRU5VRV9ESVNQT1NFX1JBRElVUyIsInVuaW9uQm91bmRzIiwiYSIsImIiLCJNYXRoIiwibWluIiwibWF4IiwiaXNJbnNpZGVWZW51ZVJvb20iLCJzaXRlIiwic2l6ZSIsIndvcmxkIiwibG9jYWwiLCJ3b3JsZFRvTG9jYWwiLCJhYnMiLCJ4Iiwid2lkdGgiLCJ6IiwiZGVwdGgiLCJET09SX0dBUCIsIkxPQkJZX0RFUFRIIiwiRkFDQURFX1dJRFRIIiwiRkFDQURFX0hFSUdIVCIsIlZFTlVFX0xPVF9GUk9OVF9HQVAiLCJWRU5VRV9MT1RfWSIsInlhd0ZhY2luZyIsImRpciIsImF0YW4yIiwiRUFTVCIsIldFU1QiLCJOT1JUSCIsIlNPVVRIIiwiU0lURV9TUEVDUyIsImRlc3RpbmF0aW9uSWQiLCJlbnRyYW5jZSIsIm91dHdhcmQiLCJidWlsZFNpdGUiLCJzcGVjIiwiZGVzdGluYXRpb24iLCJFcnJvciIsImludG8iLCJuYW1lIiwiY2F0ZWdvcnkiLCJyZXR1cm5TcG90IiwieWF3IiwibG9iYnlQb2ludCIsIkRFU1RJTkFUSU9OX1NJVEVTIiwibWFwIiwiU0lURV9JTkRFWCIsIk1hcCIsInNpdGVGb3JEZXN0aW5hdGlvbiIsImdldCIsImR5bmFtaWNEZXN0aW5hdGlvbklkIiwiY3JlYXRpb25JZCIsInNsdWciLCJ0b0xvd2VyQ2FzZSIsInJlcGxhY2UiLCJEWU5BTUlDX1NMT1RTIiwiRFlOQU1JQ19TTE9UX0NPVU5UIiwibGVuZ3RoIiwibWFrZUR5bmFtaWNTaXRlIiwic2xvdEluZGV4Iiwic2xvdCIsIk51bWJlciIsImlzRmluaXRlIiwiZmxvb3IiLCJoYXNoIiwiaSIsImNoYXJDb2RlQXQiLCJDQVRBTE9HVUVfSURTIiwiU2V0IiwiZHluYW1pY0NhY2hlIiwicmVnaXN0ZXJEeW5hbWljU2l0ZSIsInNldCIsImR5bmFtaWNTaXRlcyIsInZhbHVlcyIsImZpbHRlciIsImhhcyIsInNpdGVzQ292ZXJDYXRhbG9ndWUiLCJldmVyeSIsImlkIiwidmVudWVQbGFjZW1lbnQiLCJkaXN0YW5jZSIsInkiLCJsb2NhbFRvV29ybGQiLCJwbGFjZW1lbnQiLCJjb3MiLCJzaW4iLCJkeCIsImR6IiwidmVudWVXb3JsZEJvdW5kcyIsIm1hcmdpbiIsImhhbGZYIiwiaGFsZloiLCJzaXRlTmVhckVudHJhbmNlIiwicmFkaXVzIiwic2l0ZXMiLCJiZXN0IiwiYmVzdERpc3QiLCJkIiwiaHlwb3QiLCJpbnNpZGVMb2JieSJdLCJzb3VyY2VzIjpbImRlc3RpbmF0aW9ucy50cyJdLCJzb3VyY2VzQ29udGVudCI6WyIvKipcbiAqIFBlcnNpc3RlbnQtd29ybGQgZGVzdGluYXRpb24gc2l0ZXMgKFByaW9yaXR5IDEpLlxuICpcbiAqIFB1cmUgbGF5b3V0IGRhdGEgZm9yIHRoZSAyNCBjYXRhbG9ndWUgZGVzdGluYXRpb25zOiB3aGVyZSBlYWNoIG9uZSBmcm9udHNcbiAqIG9udG8gdGhlIG5hdmlnYWJsZSBjaXR5IHN0cmVldHMgKHRoZSBMYW5lLCBFYXN0L1dlc3QgQXZlbnVlcyBhbmQgTm9ydGhcbiAqIEF2ZW51ZSksIHdoZXJlIHRoZSBwbGF5ZXIgd2Fsa3MgaW4sIHdoZXJlIHRoZXkgY29tZSBiYWNrIG91dCwgYW5kIHdoZXJlIGl0c1xuICogZnVsbCBpbnRlcmlvciBwaHlzaWNhbGx5IHN0YW5kcyBiZWhpbmQgdGhhdCBsb3QuIE5vIFRIUkVFL1JlYWN0IGhlcmUg4oCUIHRoZVxuICogZGlzdHJpY3QgYnVpbGRlciAoZGlzdHJpY3QudHMpIHJlbmRlcnMgdGhlc2Ugc2l0ZXMgYW5kIFdvcmxkQ2FudmFzIHN0cmVhbXNcbiAqIHRoZSBpbnRlcmlvcnMsIHNvIHRlc3RzIGNhbiBwcm92ZSBldmVyeSBkZXN0aW5hdGlvbiBoYXMgZXhhY3RseSBvbmVcbiAqIHJlYWNoYWJsZSBlbnRyYW5jZSBhbmQgdGhhdCBpdHMgcm9vbSBpcyBwbGFjZWQgYXQgdGhlIHJlYWwgbG90IHJhdGhlciB0aGFuXG4gKiBpbiBhIGRpc2Nvbm5lY3RlZCBjZWxsLlxuICpcbiAqIENpdHkgZ3JvdW5kIHBsYW4gKHggZWFzdCwgeiBzb3V0aC1uZWdhdGl2ZSA9IFwiZG93biB0aGUgTGFuZVwiKTpcbiAqICAgLSBUaGUgTGFuZSBydW5zIG5vcnRoLXNvdXRoIGF0IHg9MCAoaG9tZSBhdCBpdHMgbm9ydGggZW5kLCBTdHVkaW8gMTIgYXRcbiAqICAgICBpdHMgc291dGggZW5kKSBleGFjdGx5IGFzIGJ1aWx0IGluIHNjZW5lLnRzL25laWdoYm91cmhvb2QudHMuXG4gKiAgIC0gRWFzdCBBdmVudWUgKHJvYWQgY2VudHJlIHg9NDgpIGFuZCBXZXN0IEF2ZW51ZSAoeD0tNDgpIHJ1biBwYXJhbGxlbCxcbiAqICAgICBqb2luZWQgdG8gdGhlIExhbmUgYnkgY29ubmVjdG9yIHN0cmVldHMgYXQgej0tMjQgYW5kIHRvIGVhY2ggb3RoZXIgYnlcbiAqICAgICBOb3J0aCBBdmVudWUgKHJvYWQgY2VudHJlIHo9LTg0KS4gVGhlIGF2ZW51ZXMgc2l0IGZhciBlbm91Z2ggZnJvbSB0aGVcbiAqICAgICBMYW5lIChhbmQgZnJvbSBlYWNoIG90aGVyKSB0aGF0IGV2ZXJ5IGRlc3RpbmF0aW9uIGxvdCDigJQgZmFjYWRlLCBsb2JieVxuICogICAgIGFuZCB0aGUgZnVsbCBpbnRlcmlvciBiZWhpbmQgaXQg4oCUIGZpdHMgYmV0d2VlbiBpdHMgZnJvbnRhZ2UgYW5kIHRoZVxuICogICAgIG5leHQgc3RyZWV0IHdpdGhvdXQgb3ZlcmxhcHBpbmcgcGVybWFuZW50IGNpdHkgZ2VvbWV0cnkuIFRoYXQgaXMgd2hhdFxuICogICAgIG1ha2VzIHN0cmVldC10by1pbnRlcmlvciB0cmF2ZXJzYWwgY29udGludW91czogdGhlIGFjdGl2ZSBpbnRlcmlvciBpc1xuICogICAgIGJ1aWx0IGluIHBsYWNlIG9uIGFwcHJvYWNoLCB0aGUgc3RyZWV0IHN0YXlzIHJlbmRlcmVkLCBhbmQgdGhlIHBsYXllclxuICogICAgIHdhbGtzIHRocm91Z2ggdGhlIHJlYWwgZG9vciBnYXAgKG5vIHRlbGVwb3J0LCBubyBmYWRlLCBubyBjaXR5IGhpZGluZykuXG4gKiAgIC0gRWFjaCBkZXN0aW5hdGlvbiBvd25zIGEgc3RyZWV0IGZhY2FkZSBvbiBpdHMgbG90OiBhIHJlYWwgZG9vciBnYXAgaW4gYVxuICogICAgIGNvbGxpZGVkIGZyb250IHdhbGwsIGEgc2lnbiwgYW5kIGEgbG9iYnkuIFRoZSBkZXN0aW5hdGlvbidzIGZ1bGxcbiAqICAgICBpbnRlcmlvciAobGliL3ZlbnVlczNkIGJsdWVwcmludCkgc3RhbmRzIGRpcmVjdGx5IGJlaGluZCB0aGF0IGZhY2FkZSxcbiAqICAgICByb3RhdGVkIHRvIGZhY2UgdGhlIHN0cmVldDsgb25seSB0aGUgbmVhcmVzdCByb29tIGlzIGJ1aWx0IGF0IGEgdGltZS5cbiAqL1xuXG5pbXBvcnQgeyBERVNUSU5BVElPTlMsIGZpbmREZXN0aW5hdGlvbiwgdHlwZSBEZXN0aW5hdGlvbkNhdGVnb3J5IH0gZnJvbSAnLi4vLi4vbGliL3dvcmxkRGVzdGluYXRpb25zJ1xuXG5leHBvcnQgaW50ZXJmYWNlIFZlYzIgeyB4OiBudW1iZXI7IHo6IG51bWJlciB9XG5cbi8qKiBVbml0IHZlY3RvciBwb2ludGluZyBPVVQgb2YgdGhlIGJ1aWxkaW5nIHRvd2FyZCB0aGUgc3RyZWV0LiAqL1xuZXhwb3J0IGludGVyZmFjZSBPdXR3YXJkIHsgeDogbnVtYmVyOyB6OiBudW1iZXIgfVxuXG5leHBvcnQgaW50ZXJmYWNlIERlc3RpbmF0aW9uU2l0ZSB7XG4gIGRlc3RpbmF0aW9uSWQ6IHN0cmluZ1xuICBuYW1lOiBzdHJpbmdcbiAgY2F0ZWdvcnk6IERlc3RpbmF0aW9uQ2F0ZWdvcnlcbiAgLyoqIERvb3IgY2VudHJlIG9uIHRoZSBmYWNhZGUgZnJvbnQgbGluZSAoc3RyZWV0IHNpZGUpLiAqL1xuICBlbnRyYW5jZTogVmVjMlxuICAvKiogT3V0d2FyZCBub3JtYWwgdG93YXJkIHRoZSBzdHJlZXQuICovXG4gIG91dHdhcmQ6IE91dHdhcmRcbiAgLyoqIFdoZXJlIHRoZSBwbGF5ZXIgcmVhcHBlYXJzIG9uIGV4aXQ6IGp1c3Qgb3V0c2lkZSB0aGUgZG9vciwgZmFjaW5nIHRoZSBzdHJlZXQuICovXG4gIHJldHVyblNwb3Q6IFZlYzIgJiB7IHlhdzogbnVtYmVyIH1cbiAgLyoqIFBvaW50IGp1c3QgaW5zaWRlIHRoZSBsb2JieSwgYXQgdGhlIHJvb20gdGhyZXNob2xkIHRoYXQgdHJpZ2dlcnMgc3RyZWFtaW5nLiAqL1xuICBsb2JieVBvaW50OiBWZWMyXG59XG5cbi8qKiBXaGVyZSBhIHZlbnVlIGJvZHkgc2l0cyBpbiB3b3JsZCBzcGFjZSBzbyBpdHMgZnJvbnQgd2FsbCBtZWV0cyBpdHMgbG90LiAqL1xuZXhwb3J0IGludGVyZmFjZSBWZW51ZVBsYWNlbWVudCB7XG4gIHg6IG51bWJlclxuICB5OiBudW1iZXJcbiAgejogbnVtYmVyXG4gIC8qKiBZYXcgdGhhdCB0dXJucyB0aGUgdmVudWUncyBsb2NhbCAreiBlbnRyYW5jZSB0b3dhcmQgdGhlIHN0cmVldC4gKi9cbiAgeWF3OiBudW1iZXJcbn1cblxuLyoqIFdhbGthYmxlL2RyaXZhYmxlIHJlY3RhbmdsZSBvZiB0aGUgY2l0eSBkaXN0cmljdCBzdHJlZXRzIChyb2FkcywgcGF2ZW1lbnRzXG4gKiAgYW5kIGV2ZXJ5IGZhY2FkZSBmcm9udCBsaW5lKS4gVmVudWUgbG90cyBleHRlbmQgYmV5b25kIGl0OyB3aGlsZSBhIHZlbnVlXG4gKiAgaXMgYnVpbHQgdGhlIGFjdGl2ZSBib3VuZHMgYXJlIHRoZSB1bmlvbiBvZiB0aGlzIHJlY3QgYW5kIHRoZSB2ZW51ZSdzIG93blxuICogIGxvdCByZWN0IChzZWUgYHVuaW9uQm91bmRzYCksIHNvIHdhbGtpbmcgaW4vb3V0IG5ldmVyIHRlbGVwb3J0cy5cbiAqICBtYXhaIDIxLjUgaW5jbHVkZXMgdGhlIHN0YXJ0ZXIgaG91c2UgYmFja3lhcmQgKyByb29mIGRyZXNzaW5nIChSMiBCMTpcbiAqICB0aGUgcm9vZiBiYWNrIHN0cmlwIGFuZCBjaGVzdCBzaXQgYXQgeuKJiDE54oCTMjEpLiAqL1xuZXhwb3J0IGNvbnN0IENJVFlfQk9VTkRTID0geyBtaW5YOiAtNjIsIG1heFg6IDYyLCBtaW5aOiAtOTYsIG1heFo6IDIxLjUgfVxuXG4vKiogQnVpbGQgYSB2ZW51ZSB3aGVuIHRoZSBwbGF5ZXIgZ2V0cyB0aGlzIGNsb3NlIHRvIGl0cyBlbnRyYW5jZSAobWV0cmVzKS4gKi9cbmV4cG9ydCBjb25zdCBWRU5VRV9QUkVGRVRDSF9SQURJVVMgPSAxOFxuLyoqIERpc3Bvc2UgYSBidWlsdCB2ZW51ZSB3aGVuIHRoZSBwbGF5ZXIgaXMgdGhpcyBmYXIgZnJvbSBpdHMgZW50cmFuY2UgYW5kIG91dHNpZGUgaXQuICovXG5leHBvcnQgY29uc3QgVkVOVUVfRElTUE9TRV9SQURJVVMgPSAzMFxuXG5leHBvcnQgaW50ZXJmYWNlIFdvcmxkQm91bmRzIHsgbWluWDogbnVtYmVyOyBtYXhYOiBudW1iZXI7IG1pblo6IG51bWJlcjsgbWF4WjogbnVtYmVyIH1cblxuLyoqIFNtYWxsZXN0IHJlY3RhbmdsZSBjb250YWluaW5nIGJvdGggcmVjdHMgKGNvbnRpbnVvdXMgc3RyZWV0K2xvdCBib3VuZHMpLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIHVuaW9uQm91bmRzKGE6IFdvcmxkQm91bmRzLCBiOiBXb3JsZEJvdW5kcyk6IFdvcmxkQm91bmRzIHtcbiAgcmV0dXJuIHtcbiAgICBtaW5YOiBNYXRoLm1pbihhLm1pblgsIGIubWluWCksIG1heFg6IE1hdGgubWF4KGEubWF4WCwgYi5tYXhYKSxcbiAgICBtaW5aOiBNYXRoLm1pbihhLm1pblosIGIubWluWiksIG1heFo6IE1hdGgubWF4KGEubWF4WiwgYi5tYXhaKSxcbiAgfVxufVxuXG4vKipcbiAqIFdoZXRoZXIgYSB3b3JsZCBwb3NpdGlvbiBpcyBpbnNpZGUgYSB2ZW51ZSdzIHJvb20gdm9sdW1lIChub3QgdGhlIGxvYmJ5LFxuICogbm90IHRoZSB5YXJkIGJlc2lkZSB0aGUgYnVpbGRpbmcpLiBMb2NhbCAreiBpcyB0aGUgZW50cmFuY2Ugc2lkZSwgc28gdGhlXG4gKiBmcm9udCB3YWxsIGlzIGF0ICtkZXB0aC8yOiBjcm9zc2luZyB0aGF0IHBsYW5lIGluc2lkZSB0aGUgd2lkdGggaXMgdGhlXG4gKiBzdHJlZXTihpJpbnRlcmlvciB0cmFuc2l0aW9uLlxuICovXG5leHBvcnQgZnVuY3Rpb24gaXNJbnNpZGVWZW51ZVJvb20oXG4gIHNpdGU6IERlc3RpbmF0aW9uU2l0ZSxcbiAgc2l6ZTogeyB3aWR0aDogbnVtYmVyOyBkZXB0aDogbnVtYmVyIH0sXG4gIHdvcmxkOiBWZWMyLFxuKTogYm9vbGVhbiB7XG4gIGNvbnN0IGxvY2FsID0gd29ybGRUb0xvY2FsKHNpdGUsIHNpemUsIHdvcmxkKVxuICByZXR1cm4gTWF0aC5hYnMobG9jYWwueCkgPD0gc2l6ZS53aWR0aCAvIDJcbiAgICAmJiBsb2NhbC56IDw9IHNpemUuZGVwdGggLyAyXG4gICAgJiYgbG9jYWwueiA+PSAtc2l6ZS5kZXB0aCAvIDJcbn1cblxuLyoqIEZhY2FkZSBkb29yIGdhcCB3aWR0aCAobWV0cmVzKSBhbmQgbG9iYnkgZGVwdGggYmVoaW5kIHRoZSBmcm9udCBsaW5lLiAqL1xuZXhwb3J0IGNvbnN0IERPT1JfR0FQID0gMi40XG5leHBvcnQgY29uc3QgTE9CQllfREVQVEggPSA0LjRcbmV4cG9ydCBjb25zdCBGQUNBREVfV0lEVEggPSAxMC40XG5leHBvcnQgY29uc3QgRkFDQURFX0hFSUdIVCA9IDUuMlxuXG4vKipcbiAqIERpc3RhbmNlIGZyb20gdGhlIHN0cmVldCBmcm9udCBsaW5lIHRvIHRoZSB2ZW51ZSdzIG93biBmcm9udCB3YWxsLiBUaGVcbiAqIGxvYmJ5IGlzIGV4YWN0bHkgdGhpcyBkZWVwLCBzbyB0aGUgc3RyZWFtZWQgcm9vbSdzIGVudHJhbmNlIGdhcCBsaW5lcyB1cFxuICogd2l0aCB0aGUgYmFjayBvZiB0aGUgbG9iYnkgaW5zdGVhZCBvZiBzaXR0aW5nIGluIGEgZmFyIGNlbGwuXG4gKi9cbmV4cG9ydCBjb25zdCBWRU5VRV9MT1RfRlJPTlRfR0FQID0gTE9CQllfREVQVEhcblxuLyoqXG4gKiBTbWFsbCBsaWZ0IHNvIHRoZSB2ZW51ZSBmbG9vciAodG9wIGF0IGxvY2FsIHk9MCkgY2xlYXJzIHRoZSBzdHJlZXQgc2xhYnNcbiAqICh0b3BzIGF0IHniiYgwLjEyKSB3aXRob3V0IGNyZWF0aW5nIGEgdmlzaWJsZSB0aHJlc2hvbGQgc3RlcC5cbiAqL1xuZXhwb3J0IGNvbnN0IFZFTlVFX0xPVF9ZID0gMC4xNFxuXG4vKiogWWF3IHdob3NlIGZvcndhcmQgKC1zaW4geWF3LCAtY29zIHlhdykgZXF1YWxzIGBkaXJgLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIHlhd0ZhY2luZyhkaXI6IFZlYzIpOiBudW1iZXIge1xuICByZXR1cm4gTWF0aC5hdGFuMigtZGlyLngsIC1kaXIueilcbn1cblxuaW50ZXJmYWNlIFNpdGVTcGVjIHtcbiAgZGVzdGluYXRpb25JZDogc3RyaW5nXG4gIGVudHJhbmNlOiBWZWMyXG4gIG91dHdhcmQ6IE91dHdhcmRcbn1cblxuY29uc3QgRUFTVDogT3V0d2FyZCA9IHsgeDogMSwgejogMCB9XG5jb25zdCBXRVNUOiBPdXR3YXJkID0geyB4OiAtMSwgejogMCB9XG5jb25zdCBOT1JUSDogT3V0d2FyZCA9IHsgeDogMCwgejogLTEgfVxuY29uc3QgU09VVEg6IE91dHdhcmQgPSB7IHg6IDAsIHo6IDEgfVxuXG4vKipcbiAqIFRoZSAyNCBzdHJlZXQgc2l0ZXMsIGdyb3VwZWQgYnkgZGlzdHJpY3QgcXVhcnRlciBzbyB3YWxraW5nIHRoZSBjaXR5IGZlZWxzXG4gKiB6b25lZDogY29tbWVyY2lhbCBvbiBFYXN0IEF2ZW51ZSdzIGVhc3Qgc2lkZSwgZm9vZC9sZWlzdXJlIG9uIGl0cyB3ZXN0XG4gKiBzaWRlLCByZXNpZGVudGlhbCBvbiBXZXN0IEF2ZW51ZSwgY3VsdHVyYWwgYWxvbmcgTm9ydGggQXZlbnVlLCBhbmQgdGhlXG4gKiBNdXNldW0gcmUtZnJvbnRpbmcgdGhlIG9sZCB3ZXN0IExhbmUgbG90IGF0IHo9LTEyLlxuICovXG5jb25zdCBTSVRFX1NQRUNTOiByZWFkb25seSBTaXRlU3BlY1tdID0gW1xuICAvLyBUaGUgTGFuZTogdGhlIE11c2V1bSB0YWtlcyB0aGUgZm9ybWVyIHNvbGlkIHdlc3QgbG90LiBJdHMgZW50cmFuY2Ugc2l0c1xuICAvLyBhdCB6PS0xNi41IHNvIHRoZSByb29tICgxOCBtIHdpZGUsIHogLTI1LjUuLi03LjUpIGNsZWFycyB0aGUgYm91dGlxdWUnc1xuICAvLyBiYWNrIHdhbGwgYW5kIHRyaWFsLXJvb20gcGFydGl0aW9uICh6ID49IC02LjUpIGVudGlyZWx5LlxuICB7IGRlc3RpbmF0aW9uSWQ6ICdvcnZ5bmUtbXVzZXVtJywgZW50cmFuY2U6IHsgeDogLTguNywgejogLTE2LjUgfSwgb3V0d2FyZDogRUFTVCB9LFxuICAvLyBFYXN0IEF2ZW51ZSAoY2VudHJlIHg9NDgpLCBlYXN0IHNpZGUgKGZyb250cyBmYWNlIHdlc3QpOiBjb21tZXJjaWFsLlxuICB7IGRlc3RpbmF0aW9uSWQ6ICdsdXh1cnktc2hvcHBpbmctYXZlbnVlJywgZW50cmFuY2U6IHsgeDogNTMuNCwgejogMiB9LCBvdXR3YXJkOiBXRVNUIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ2pld2VsbGVyeS1kaXN0cmljdCcsIGVudHJhbmNlOiB7IHg6IDUzLjQsIHo6IC0xMCB9LCBvdXR3YXJkOiBXRVNUIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ3RoZW1lLXBhcmtzJywgZW50cmFuY2U6IHsgeDogNTMuNCwgejogLTIyIH0sIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnZnVybml0dXJlLW1hcmtldCcsIGVudHJhbmNlOiB7IHg6IDUzLjQsIHo6IC0zNCB9LCBvdXR3YXJkOiBXRVNUIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ3RlY2hub2xvZ3ktY2VudHJlJywgZW50cmFuY2U6IHsgeDogNTMuNCwgejogLTQ2IH0sIG91dHdhcmQ6IFdFU1QgfSxcbiAgLy8gRWFzdCBBdmVudWUsIHdlc3Qgc2lkZSAoZnJvbnRzIGZhY2UgZWFzdCBvbnRvIHRoZSBhdmVudWUpOiBmb29kICYgbGVpc3VyZS5cbiAgLy8gVGhlIGJsb2NrIGJldHdlZW4gdGhlIExhbmUgZnJvbnRhZ2UgKHjiiYgxMy45KSBhbmQgdGhlc2UgZmFjYWRlcyAoeD00Mi42KVxuICAvLyBpcyB+MjkgbSBkZWVwIOKAlCBlbm91Z2ggZm9yIHRoZSBkZWVwZXN0IGludGVyaW9yICgyNCBtKSBwbHVzIGl0cyBsb2JieS5cbiAgeyBkZXN0aW5hdGlvbklkOiAnZm9vZC1tYXJrZXRzJywgZW50cmFuY2U6IHsgeDogNDIuNiwgejogMiB9LCBvdXR3YXJkOiBFQVNUIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ2VudGVydGFpbm1lbnQtY29tcGxleCcsIGVudHJhbmNlOiB7IHg6IDQyLjYsIHo6IC0xMCB9LCBvdXR3YXJkOiBFQVNUIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ2xpYnJhcmllcy1ib29rc3RvcmVzJywgZW50cmFuY2U6IHsgeDogNDIuNiwgejogLTM0IH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnd2VsbG5lc3MtY2VudHJlJywgZW50cmFuY2U6IHsgeDogNDIuNiwgejogLTQ2IH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgLy8gV2VzdCBBdmVudWUgKGNlbnRyZSB4PS00OCksIGVhc3Qgc2lkZSAoZnJvbnRzIGZhY2Ugd2VzdCk6IHJlc2lkZW50aWFsLlxuICB7IGRlc3RpbmF0aW9uSWQ6ICdsdXh1cnktcmVzaWRlbmNlcycsIGVudHJhbmNlOiB7IHg6IC00Mi42LCB6OiAyIH0sIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnYXBhcnRtZW50LXRvd2VycycsIGVudHJhbmNlOiB7IHg6IC00Mi42LCB6OiAtMTAgfSwgb3V0d2FyZDogV0VTVCB9LFxuICB7IGRlc3RpbmF0aW9uSWQ6ICd3YXRlcmZyb250LXJlc2lkZW5jZXMnLCBlbnRyYW5jZTogeyB4OiAtNDIuNiwgejogLTM0IH0sIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnbW91bnRhaW4tcmV0cmVhdHMnLCBlbnRyYW5jZTogeyB4OiAtNDIuNiwgejogLTQ2IH0sIG91dHdhcmQ6IFdFU1QgfSxcbiAgLy8gV2VzdCBBdmVudWUsIHdlc3Qgc2lkZSAoZnJvbnRzIGZhY2UgZWFzdCBvbnRvIHRoZSBhdmVudWUpOiByZXRyZWF0cy5cbiAgeyBkZXN0aW5hdGlvbklkOiAnY291bnRyeXNpZGUtdmlsbGFzJywgZW50cmFuY2U6IHsgeDogLTUzLjQsIHo6IDIgfSwgb3V0d2FyZDogRUFTVCB9LFxuICB7IGRlc3RpbmF0aW9uSWQ6ICdvcnZ5bmUtYmVhY2gnLCBlbnRyYW5jZTogeyB4OiAtNTMuNCwgejogLTEwIH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnc3BvcnRzLWNvbXBsZXgnLCBlbnRyYW5jZTogeyB4OiAtNTMuNCwgejogLTIyIH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnaXNsYW5kLWdldGF3YXknLCBlbnRyYW5jZTogeyB4OiAtNTMuNCwgejogLTM0IH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgeyBkZXN0aW5hdGlvbklkOiAnYm90YW5pY2FsLWdhcmRlbnMnLCBlbnRyYW5jZTogeyB4OiAtNTMuNCwgejogLTQ2IH0sIG91dHdhcmQ6IEVBU1QgfSxcbiAgLy8gTm9ydGggQXZlbnVlIChjZW50cmUgej0tODQpLCBub3J0aCBzaWRlIChmcm9udHMgZmFjZSBzb3V0aCk6IGN1bHR1cmFsLlxuICAvLyBMb3RzIGV4dGVuZCBub3J0aCBwYXN0IHRoZSBhdmVudWU7IG5vIHBlcm1hbmVudCBnZW9tZXRyeSBzdGFuZHMgdGhlcmUuXG4gIHsgZGVzdGluYXRpb25JZDogJ2FydC1nYWxsZXJpZXMnLCBlbnRyYW5jZTogeyB4OiAtMTgsIHo6IC04OS40IH0sIG91dHdhcmQ6IFNPVVRIIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ2hpc3RvcmljYWwtcXVhcnRlcicsIGVudHJhbmNlOiB7IHg6IC02LCB6OiAtODkuNCB9LCBvdXR3YXJkOiBTT1VUSCB9LFxuICB7IGRlc3RpbmF0aW9uSWQ6ICdjb25jZXJ0LXZlbnVlcycsIGVudHJhbmNlOiB7IHg6IDYsIHo6IC04OS40IH0sIG91dHdhcmQ6IFNPVVRIIH0sXG4gIHsgZGVzdGluYXRpb25JZDogJ3RoZWF0cmVzJywgZW50cmFuY2U6IHsgeDogMTgsIHo6IC04OS40IH0sIG91dHdhcmQ6IFNPVVRIIH0sXG4gIC8vIE5vcnRoIEF2ZW51ZSwgc291dGggc2lkZTogdGhlIGZlc3RpdmFscyBzaXRlIGZhY2VzIG5vcnRoIG9udG8gdGhlIGF2ZW51ZS5cbiAgLy8gSXRzIGxvdCBydW5zIHNvdXRoIHRvIHriiYgtNTAsIGNsZWFyIG9mIFN0dWRpbyBHcmVlbiAoeiAtNDYuNS4uLTMzLjUpIGFuZFxuICAvLyBvZiB0aGUgY29ubmVjdG9yIHN0cmVldCAoej0tMjQpLlxuICB7IGRlc3RpbmF0aW9uSWQ6ICdjdWx0dXJhbC1mZXN0aXZhbHMnLCBlbnRyYW5jZTogeyB4OiAwLCB6OiAtNzguNiB9LCBvdXR3YXJkOiBOT1JUSCB9LFxuXVxuXG5mdW5jdGlvbiBidWlsZFNpdGUoc3BlYzogU2l0ZVNwZWMpOiBEZXN0aW5hdGlvblNpdGUge1xuICBjb25zdCBkZXN0aW5hdGlvbiA9IGZpbmREZXN0aW5hdGlvbihzcGVjLmRlc3RpbmF0aW9uSWQpXG4gIGlmICghZGVzdGluYXRpb24pIHRocm93IG5ldyBFcnJvcihgVW5rbm93biBkZXN0aW5hdGlvbiBmb3Igc2l0ZTogJHtzcGVjLmRlc3RpbmF0aW9uSWR9YClcbiAgY29uc3QgaW50byA9IHsgeDogLXNwZWMub3V0d2FyZC54LCB6OiAtc3BlYy5vdXR3YXJkLnogfVxuICByZXR1cm4ge1xuICAgIGRlc3RpbmF0aW9uSWQ6IHNwZWMuZGVzdGluYXRpb25JZCxcbiAgICBuYW1lOiBkZXN0aW5hdGlvbi5uYW1lLFxuICAgIGNhdGVnb3J5OiBkZXN0aW5hdGlvbi5jYXRlZ29yeSxcbiAgICBlbnRyYW5jZTogeyAuLi5zcGVjLmVudHJhbmNlIH0sXG4gICAgb3V0d2FyZDogeyAuLi5zcGVjLm91dHdhcmQgfSxcbiAgICByZXR1cm5TcG90OiB7XG4gICAgICB4OiBzcGVjLmVudHJhbmNlLnggKyBzcGVjLm91dHdhcmQueCAqIDEuNyxcbiAgICAgIHo6IHNwZWMuZW50cmFuY2UueiArIHNwZWMub3V0d2FyZC56ICogMS43LFxuICAgICAgeWF3OiB5YXdGYWNpbmcoc3BlYy5vdXR3YXJkKSxcbiAgICB9LFxuICAgIGxvYmJ5UG9pbnQ6IHtcbiAgICAgIHg6IHNwZWMuZW50cmFuY2UueCArIGludG8ueCAqIChWRU5VRV9MT1RfRlJPTlRfR0FQIC0gMC41KSxcbiAgICAgIHo6IHNwZWMuZW50cmFuY2UueiArIGludG8ueiAqIChWRU5VRV9MT1RfRlJPTlRfR0FQIC0gMC41KSxcbiAgICB9LFxuICB9XG59XG5cbmV4cG9ydCBjb25zdCBERVNUSU5BVElPTl9TSVRFUzogcmVhZG9ubHkgRGVzdGluYXRpb25TaXRlW10gPSBTSVRFX1NQRUNTLm1hcChidWlsZFNpdGUpXG5cbmNvbnN0IFNJVEVfSU5ERVggPSBuZXcgTWFwKERFU1RJTkFUSU9OX1NJVEVTLm1hcChzaXRlID0+IFtzaXRlLmRlc3RpbmF0aW9uSWQsIHNpdGVdKSlcblxuZXhwb3J0IGZ1bmN0aW9uIHNpdGVGb3JEZXN0aW5hdGlvbihkZXN0aW5hdGlvbklkOiBzdHJpbmcpOiBEZXN0aW5hdGlvblNpdGUgfCB1bmRlZmluZWQge1xuICByZXR1cm4gU0lURV9JTkRFWC5nZXQoZGVzdGluYXRpb25JZClcbn1cblxuLyoqIFN0YWJsZSBkeW5hbWljIGlkIGZvciBhIGNyZWF0b3IgdmVudWUgKHJlZ2lzdHJ5LXNhZmUgc2x1ZykuICovXG5leHBvcnQgZnVuY3Rpb24gZHluYW1pY0Rlc3RpbmF0aW9uSWQoY3JlYXRpb25JZDogc3RyaW5nKTogc3RyaW5nIHtcbiAgY29uc3Qgc2x1ZyA9IGNyZWF0aW9uSWQudG9Mb3dlckNhc2UoKS5yZXBsYWNlKC9eY3JbXy1dLywgJycpLnJlcGxhY2UoL1teYS16MC05XSsvZywgJy0nKS5yZXBsYWNlKC9eLSt8LSskL2csICcnKVxuICByZXR1cm4gYGNyLSR7c2x1ZyB8fCAndmVudWUnfWBcbn1cblxuLyoqXG4gKiBTdHJlZXQgc2xvdHMgZm9yIGNyZWF0b3IgdmVudWVzOiB0aGUgc2l4IHNwYXJlIHNvdXRoLWF2ZW51ZSBsb3RzIHBsdXNcbiAqIHRoZSBzaXggc3BhcmUgYXZlbnVlIGdhcHMgYmV0d2VlbiBjYXRhbG9ndWUgZW50cmFuY2VzICh6PS0xNi8tMjgvLTQwXG4gKiBvbiBib3RoIGF2ZW51ZXMpLCBhbGwgaW5zaWRlIENJVFlfQk9VTkRTIGFuZCBjbGVhciBvZiBhdXRob3JlZCBkb29ycy5cbiAqIFJlZ2lzdHJhdGlvbiBhc3NpZ25zIHNsb3RzIGJ5IG9yZGVyIChzZWUgcmVnaXN0ZXJEeW5hbWljU2l0ZSBjYWxsZXJzKVxuICogc28gdGhlIGZpcnN0IHR3ZWx2ZSB2ZW51ZXMgbmV2ZXIgY29sbGlkZTsgYmV5b25kIGNhcGFjaXR5IHRoZSBjYWxsZXJcbiAqIHN0b3BzIHJlZ2lzdGVyaW5nIGluc3RlYWQgb2Ygb3ZlcmxhcHBpbmcgZmFjYWRlcy5cbiAqL1xuZXhwb3J0IGNvbnN0IERZTkFNSUNfU0xPVFM6IFJlYWRvbmx5QXJyYXk8eyB4OiBudW1iZXI7IHo6IG51bWJlcjsgb3V0d2FyZDogT3V0d2FyZCB9PiA9IFtcbiAgeyB4OiAzMCwgejogLTg5LjQsIG91dHdhcmQ6IFNPVVRIIH0sXG4gIHsgeDogNDIsIHo6IC04OS40LCBvdXR3YXJkOiBTT1VUSCB9LFxuICB7IHg6IDU0LCB6OiAtODkuNCwgb3V0d2FyZDogU09VVEggfSxcbiAgeyB4OiAtMzAsIHo6IC04OS40LCBvdXR3YXJkOiBTT1VUSCB9LFxuICB7IHg6IC00MiwgejogLTg5LjQsIG91dHdhcmQ6IFNPVVRIIH0sXG4gIHsgeDogLTU0LCB6OiAtODkuNCwgb3V0d2FyZDogU09VVEggfSxcbiAgeyB4OiA1My40LCB6OiAtMTYsIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyB4OiA1My40LCB6OiAtMjgsIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyB4OiA1My40LCB6OiAtNDAsIG91dHdhcmQ6IFdFU1QgfSxcbiAgeyB4OiAtNTMuNCwgejogLTE2LCBvdXR3YXJkOiBFQVNUIH0sXG4gIHsgeDogLTUzLjQsIHo6IC0yOCwgb3V0d2FyZDogRUFTVCB9LFxuICB7IHg6IC01My40LCB6OiAtNDAsIG91dHdhcmQ6IEVBU1QgfSxcbl1cblxuZXhwb3J0IGNvbnN0IERZTkFNSUNfU0xPVF9DT1VOVCA9IERZTkFNSUNfU0xPVFMubGVuZ3RoXG5cbi8qKlxuICogQSBzdHJlZXQgc2l0ZSBmb3IgYSBjcmVhdG9yIHZlbnVlLCBvbiBhIHNwYXJlIHN0cmVldCBsb3QgKG5vIGZhY2FkZSBpc1xuICogYnVpbHQgZm9yIGR5bmFtaWMgc2l0ZXMg4oCUIHRyYXZlbCBpcyBwb3J0YWwtb25seSBpbiB0aGlzIHNsaWNlKS4gVGhlXG4gKiBpbnRlcmlvciBzdGFuZHMgYmVoaW5kIHRoZSBlbnRyYW5jZSBsaWtlIGV2ZXJ5IGNhdGFsb2d1ZSB2ZW51ZS5cbiAqIGBzbG90SW5kZXhgIChyZWdpc3RyYXRpb24gb3JkZXIpIGRldGVybWluaXN0aWNhbGx5IGNsYWltcyBhIGZyZWUgc2xvdDtcbiAqIHdpdGhvdXQgaXQgdGhlIHNsb3QgaXMgaGFzaC1kZXJpdmVkIGZyb20gdGhlIGRlc3RpbmF0aW9uIGlkLlxuICovXG5leHBvcnQgZnVuY3Rpb24gbWFrZUR5bmFtaWNTaXRlKFxuICBkZXN0aW5hdGlvbklkOiBzdHJpbmcsXG4gIG5hbWU6IHN0cmluZyxcbiAgY2F0ZWdvcnk6IERlc3RpbmF0aW9uQ2F0ZWdvcnksXG4gIHNsb3RJbmRleD86IG51bWJlcixcbik6IERlc3RpbmF0aW9uU2l0ZSB7XG4gIGxldCBzbG90ID0gRFlOQU1JQ19TTE9UU1swXVxuICBpZiAoc2xvdEluZGV4ICE9IG51bGwgJiYgTnVtYmVyLmlzRmluaXRlKHNsb3RJbmRleCkgJiYgc2xvdEluZGV4ID49IDApIHtcbiAgICBzbG90ID0gRFlOQU1JQ19TTE9UU1tNYXRoLmZsb29yKHNsb3RJbmRleCkgJSBEWU5BTUlDX1NMT1RTLmxlbmd0aF1cbiAgfSBlbHNlIHtcbiAgICBsZXQgaGFzaCA9IDBcbiAgICBmb3IgKGxldCBpID0gMDsgaSA8IGRlc3RpbmF0aW9uSWQubGVuZ3RoOyBpKyspIGhhc2ggPSAoaGFzaCAqIDMxICsgZGVzdGluYXRpb25JZC5jaGFyQ29kZUF0KGkpKSA+Pj4gMFxuICAgIHNsb3QgPSBEWU5BTUlDX1NMT1RTW2hhc2ggJSBEWU5BTUlDX1NMT1RTLmxlbmd0aF1cbiAgfVxuICBjb25zdCBlbnRyYW5jZSA9IHsgeDogc2xvdC54LCB6OiBzbG90LnogfVxuICBjb25zdCBvdXR3YXJkID0geyAuLi5zbG90Lm91dHdhcmQgfVxuICBjb25zdCBpbnRvID0geyB4OiAtb3V0d2FyZC54LCB6OiAtb3V0d2FyZC56IH1cbiAgcmV0dXJuIHtcbiAgICBkZXN0aW5hdGlvbklkLFxuICAgIG5hbWUsXG4gICAgY2F0ZWdvcnksXG4gICAgZW50cmFuY2UsXG4gICAgb3V0d2FyZCxcbiAgICByZXR1cm5TcG90OiB7XG4gICAgICB4OiBlbnRyYW5jZS54ICsgb3V0d2FyZC54ICogMS43LFxuICAgICAgejogZW50cmFuY2UueiArIG91dHdhcmQueiAqIDEuNyxcbiAgICAgIHlhdzogeWF3RmFjaW5nKG91dHdhcmQpLFxuICAgIH0sXG4gICAgbG9iYnlQb2ludDoge1xuICAgICAgeDogZW50cmFuY2UueCArIGludG8ueCAqIChWRU5VRV9MT1RfRlJPTlRfR0FQIC0gMC41KSxcbiAgICAgIHo6IGVudHJhbmNlLnogKyBpbnRvLnogKiAoVkVOVUVfTE9UX0ZST05UX0dBUCAtIDAuNSksXG4gICAgfSxcbiAgfVxufVxuXG5jb25zdCBDQVRBTE9HVUVfSURTID0gbmV3IFNldChERVNUSU5BVElPTl9TSVRFUy5tYXAoc2l0ZSA9PiBzaXRlLmRlc3RpbmF0aW9uSWQpKVxubGV0IGR5bmFtaWNDYWNoZTogRGVzdGluYXRpb25TaXRlW10gfCBudWxsID0gbnVsbFxuXG5leHBvcnQgZnVuY3Rpb24gcmVnaXN0ZXJEeW5hbWljU2l0ZShzaXRlOiBEZXN0aW5hdGlvblNpdGUpOiBEZXN0aW5hdGlvblNpdGUge1xuICBTSVRFX0lOREVYLnNldChzaXRlLmRlc3RpbmF0aW9uSWQsIHNpdGUpXG4gIGR5bmFtaWNDYWNoZSA9IG51bGxcbiAgcmV0dXJuIHNpdGVcbn1cblxuLyoqIENyZWF0b3ItcmVnaXN0ZXJlZCBzaXRlcyAobm90IHBhcnQgb2YgdGhlIHN0YXRpYyBjYXRhbG9ndWUgc3RyZWV0cykuXG4gKiAgQ2FjaGVkOiB0aGlzIHJ1bnMgZXZlcnkgZnJhbWUgaW4gdGhlIHdvcmxkIGxvb3AsIGFuZCB0aGUgcmVnaXN0cnkgb25seVxuICogIGNoYW5nZXMgdGhyb3VnaCByZWdpc3RlckR5bmFtaWNTaXRlLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIGR5bmFtaWNTaXRlcygpOiBEZXN0aW5hdGlvblNpdGVbXSB7XG4gIGlmIChkeW5hbWljQ2FjaGUgPT09IG51bGwpIHtcbiAgICBkeW5hbWljQ2FjaGUgPSBbLi4uU0lURV9JTkRFWC52YWx1ZXMoKV0uZmlsdGVyKHNpdGUgPT4gIUNBVEFMT0dVRV9JRFMuaGFzKHNpdGUuZGVzdGluYXRpb25JZCkpXG4gIH1cbiAgcmV0dXJuIGR5bmFtaWNDYWNoZVxufVxuXG4vKiogRXZlcnkgY2F0YWxvZ3VlIGRlc3RpbmF0aW9uIGhhcyBhIHNpdGUgKGFuZCB2aWNlIHZlcnNhKS4gKi9cbmV4cG9ydCBmdW5jdGlvbiBzaXRlc0NvdmVyQ2F0YWxvZ3VlKCk6IGJvb2xlYW4ge1xuICBpZiAoREVTVElOQVRJT05fU0lURVMubGVuZ3RoICE9PSBERVNUSU5BVElPTlMubGVuZ3RoKSByZXR1cm4gZmFsc2VcbiAgcmV0dXJuIERFU1RJTkFUSU9OUy5ldmVyeShkZXN0aW5hdGlvbiA9PiBTSVRFX0lOREVYLmhhcyhkZXN0aW5hdGlvbi5pZCkpXG59XG5cbi8qKlxuICogUGxhY2UgYSB2ZW51ZSdzIGNlbnRyZSBzbyBpdHMgbG9jYWwgZnJvbnQgd2FsbCAoYXQgK2RlcHRoLzIsIHdoZXJlIHRoZVxuICogZW50cmFuY2UgZ2FwIGlzKSBsYW5kcyBWRU5VRV9MT1RfRlJPTlRfR0FQIGJlaGluZCB0aGUgc3RyZWV0IGVudHJhbmNlIGFuZFxuICogaXRzIGxvY2FsICt6IGZhY2VzIHRoZSBzdHJlZXQuXG4gKi9cbmV4cG9ydCBmdW5jdGlvbiB2ZW51ZVBsYWNlbWVudChcbiAgc2l0ZTogRGVzdGluYXRpb25TaXRlLFxuICBzaXplOiB7IGRlcHRoOiBudW1iZXIgfSxcbik6IFZlbnVlUGxhY2VtZW50IHtcbiAgY29uc3QgaW50byA9IHsgeDogLXNpdGUub3V0d2FyZC54LCB6OiAtc2l0ZS5vdXR3YXJkLnogfVxuICBjb25zdCBkaXN0YW5jZSA9IFZFTlVFX0xPVF9GUk9OVF9HQVAgKyBzaXplLmRlcHRoIC8gMlxuICByZXR1cm4ge1xuICAgIHg6IHNpdGUuZW50cmFuY2UueCArIGludG8ueCAqIGRpc3RhbmNlLFxuICAgIHk6IFZFTlVFX0xPVF9ZLFxuICAgIHo6IHNpdGUuZW50cmFuY2UueiArIGludG8ueiAqIGRpc3RhbmNlLFxuICAgIHlhdzogTWF0aC5hdGFuMihzaXRlLm91dHdhcmQueCwgc2l0ZS5vdXR3YXJkLnopLFxuICB9XG59XG5cbmV4cG9ydCBmdW5jdGlvbiBsb2NhbFRvV29ybGQoXG4gIHNpdGU6IERlc3RpbmF0aW9uU2l0ZSxcbiAgc2l6ZTogeyBkZXB0aDogbnVtYmVyIH0sXG4gIGxvY2FsOiBWZWMyLFxuKTogVmVjMiB7XG4gIGNvbnN0IHBsYWNlbWVudCA9IHZlbnVlUGxhY2VtZW50KHNpdGUsIHNpemUpXG4gIGNvbnN0IGNvcyA9IE1hdGguY29zKHBsYWNlbWVudC55YXcpXG4gIGNvbnN0IHNpbiA9IE1hdGguc2luKHBsYWNlbWVudC55YXcpXG4gIHJldHVybiB7XG4gICAgeDogcGxhY2VtZW50LnggKyBsb2NhbC54ICogY29zICsgbG9jYWwueiAqIHNpbixcbiAgICB6OiBwbGFjZW1lbnQueiAtIGxvY2FsLnggKiBzaW4gKyBsb2NhbC56ICogY29zLFxuICB9XG59XG5cbmV4cG9ydCBmdW5jdGlvbiB3b3JsZFRvTG9jYWwoXG4gIHNpdGU6IERlc3RpbmF0aW9uU2l0ZSxcbiAgc2l6ZTogeyBkZXB0aDogbnVtYmVyIH0sXG4gIHdvcmxkOiBWZWMyLFxuKTogVmVjMiB7XG4gIGNvbnN0IHBsYWNlbWVudCA9IHZlbnVlUGxhY2VtZW50KHNpdGUsIHNpemUpXG4gIGNvbnN0IGNvcyA9IE1hdGguY29zKHBsYWNlbWVudC55YXcpXG4gIGNvbnN0IHNpbiA9IE1hdGguc2luKHBsYWNlbWVudC55YXcpXG4gIGNvbnN0IGR4ID0gd29ybGQueCAtIHBsYWNlbWVudC54XG4gIGNvbnN0IGR6ID0gd29ybGQueiAtIHBsYWNlbWVudC56XG4gIHJldHVybiB7XG4gICAgeDogZHggKiBjb3MgLSBkeiAqIHNpbixcbiAgICB6OiBkeCAqIHNpbiArIGR6ICogY29zLFxuICB9XG59XG5cbi8qKiBXb3JsZC1zcGFjZSB3YWxrIGJvdW5kcyBvZiBhIHZlbnVlIHJvb20gc3RhbmRpbmcgYXQgaXRzIHJlYWwgbG90LiAqL1xuZXhwb3J0IGZ1bmN0aW9uIHZlbnVlV29ybGRCb3VuZHMoXG4gIHNpdGU6IERlc3RpbmF0aW9uU2l0ZSxcbiAgc2l6ZTogeyB3aWR0aDogbnVtYmVyOyBkZXB0aDogbnVtYmVyIH0sXG4pOiB7IG1pblg6IG51bWJlcjsgbWF4WDogbnVtYmVyOyBtaW5aOiBudW1iZXI7IG1heFo6IG51bWJlciB9IHtcbiAgY29uc3QgbWFyZ2luID0gMS4yXG4gIGNvbnN0IHBsYWNlbWVudCA9IHZlbnVlUGxhY2VtZW50KHNpdGUsIHNpemUpXG4gIGNvbnN0IGNvcyA9IE1hdGguYWJzKE1hdGguY29zKHBsYWNlbWVudC55YXcpKVxuICBjb25zdCBzaW4gPSBNYXRoLmFicyhNYXRoLnNpbihwbGFjZW1lbnQueWF3KSlcbiAgY29uc3QgaGFsZlggPSAoc2l6ZS53aWR0aCAvIDIpICogY29zICsgKHNpemUuZGVwdGggLyAyKSAqIHNpbiArIG1hcmdpblxuICBjb25zdCBoYWxmWiA9IChzaXplLndpZHRoIC8gMikgKiBzaW4gKyAoc2l6ZS5kZXB0aCAvIDIpICogY29zICsgbWFyZ2luXG4gIHJldHVybiB7XG4gICAgbWluWDogcGxhY2VtZW50LnggLSBoYWxmWCxcbiAgICBtYXhYOiBwbGFjZW1lbnQueCArIGhhbGZYLFxuICAgIG1pblo6IHBsYWNlbWVudC56IC0gaGFsZlosXG4gICAgbWF4WjogcGxhY2VtZW50LnogKyBoYWxmWixcbiAgfVxufVxuXG4vKiogTmVhcmVzdCBzaXRlIGVudHJhbmNlIHdpdGhpbiBgcmFkaXVzYCBtZXRyZXMgb2YgYSBzdHJlZXQgcG9zaXRpb24sIGlmIGFueS4gKi9cbmV4cG9ydCBmdW5jdGlvbiBzaXRlTmVhckVudHJhbmNlKFxuICB4OiBudW1iZXIsXG4gIHo6IG51bWJlcixcbiAgcmFkaXVzID0gMi42LFxuICBzaXRlczogcmVhZG9ubHkgRGVzdGluYXRpb25TaXRlW10gPSBERVNUSU5BVElPTl9TSVRFUyxcbik6IERlc3RpbmF0aW9uU2l0ZSB8IG51bGwge1xuICBsZXQgYmVzdDogRGVzdGluYXRpb25TaXRlIHwgbnVsbCA9IG51bGxcbiAgbGV0IGJlc3REaXN0ID0gcmFkaXVzXG4gIGZvciAoY29uc3Qgc2l0ZSBvZiBzaXRlcykge1xuICAgIGNvbnN0IGQgPSBNYXRoLmh5cG90KHggLSBzaXRlLmVudHJhbmNlLngsIHogLSBzaXRlLmVudHJhbmNlLnopXG4gICAgaWYgKGQgPCBiZXN0RGlzdCkgeyBiZXN0ID0gc2l0ZTsgYmVzdERpc3QgPSBkIH1cbiAgfVxuICByZXR1cm4gYmVzdFxufVxuXG4vKiogV2hldGhlciBhIHN0cmVldCBwb3NpdGlvbiBpcyBpbnNpZGUgYSBzaXRlJ3MgbG9iYnkgdHJpZ2dlci4gKi9cbmV4cG9ydCBmdW5jdGlvbiBpbnNpZGVMb2JieShzaXRlOiBEZXN0aW5hdGlvblNpdGUsIHg6IG51bWJlciwgejogbnVtYmVyKTogYm9vbGVhbiB7XG4gIHJldHVybiBNYXRoLmh5cG90KHggLSBzaXRlLmxvYmJ5UG9pbnQueCwgeiAtIHNpdGUubG9iYnlQb2ludC56KSA8PSAxLjVcbn1cbiJdLCJtYXBwaW5ncyI6IkFBQUE7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTs7QUFFQSxTQUFTQSxZQUFZLEVBQUVDLGVBQWUsUUFBa0MsNkJBQTZCOztBQUlyRzs7QUFpQkE7O0FBU0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0EsT0FBTyxNQUFNQyxXQUFXLEdBQUc7RUFBRUMsSUFBSSxFQUFFLENBQUMsRUFBRTtFQUFFQyxJQUFJLEVBQUUsRUFBRTtFQUFFQyxJQUFJLEVBQUUsQ0FBQyxFQUFFO0VBQUVDLElBQUksRUFBRTtBQUFLLENBQUM7O0FBRXpFO0FBQ0EsT0FBTyxNQUFNQyxxQkFBcUIsR0FBRyxFQUFFO0FBQ3ZDO0FBQ0EsT0FBTyxNQUFNQyxvQkFBb0IsR0FBRyxFQUFFO0FBSXRDO0FBQ0EsT0FBTyxTQUFTQyxXQUFXQSxDQUFDQyxDQUFjLEVBQUVDLENBQWMsRUFBZTtFQUN2RSxPQUFPO0lBQ0xSLElBQUksRUFBRVMsSUFBSSxDQUFDQyxHQUFHLENBQUNILENBQUMsQ0FBQ1AsSUFBSSxFQUFFUSxDQUFDLENBQUNSLElBQUksQ0FBQztJQUFFQyxJQUFJLEVBQUVRLElBQUksQ0FBQ0UsR0FBRyxDQUFDSixDQUFDLENBQUNOLElBQUksRUFBRU8sQ0FBQyxDQUFDUCxJQUFJLENBQUM7SUFDOURDLElBQUksRUFBRU8sSUFBSSxDQUFDQyxHQUFHLENBQUNILENBQUMsQ0FBQ0wsSUFBSSxFQUFFTSxDQUFDLENBQUNOLElBQUksQ0FBQztJQUFFQyxJQUFJLEVBQUVNLElBQUksQ0FBQ0UsR0FBRyxDQUFDSixDQUFDLENBQUNKLElBQUksRUFBRUssQ0FBQyxDQUFDTCxJQUFJO0VBQy9ELENBQUM7QUFDSDs7QUFFQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQSxPQUFPLFNBQVNTLGlCQUFpQkEsQ0FDL0JDLElBQXFCLEVBQ3JCQyxJQUFzQyxFQUN0Q0MsS0FBVyxFQUNGO0VBQ1QsTUFBTUMsS0FBSyxHQUFHQyxZQUFZLENBQUNKLElBQUksRUFBRUMsSUFBSSxFQUFFQyxLQUFLLENBQUM7RUFDN0MsT0FBT04sSUFBSSxDQUFDUyxHQUFHLENBQUNGLEtBQUssQ0FBQ0csQ0FBQyxDQUFDLElBQUlMLElBQUksQ0FBQ00sS0FBSyxHQUFHLENBQUMsSUFDckNKLEtBQUssQ0FBQ0ssQ0FBQyxJQUFJUCxJQUFJLENBQUNRLEtBQUssR0FBRyxDQUFDLElBQ3pCTixLQUFLLENBQUNLLENBQUMsSUFBSSxDQUFDUCxJQUFJLENBQUNRLEtBQUssR0FBRyxDQUFDO0FBQ2pDOztBQUVBO0FBQ0EsT0FBTyxNQUFNQyxRQUFRLEdBQUcsR0FBRztBQUMzQixPQUFPLE1BQU1DLFdBQVcsR0FBRyxHQUFHO0FBQzlCLE9BQU8sTUFBTUMsWUFBWSxHQUFHLElBQUk7QUFDaEMsT0FBTyxNQUFNQyxhQUFhLEdBQUcsR0FBRzs7QUFFaEM7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBLE9BQU8sTUFBTUMsbUJBQW1CLEdBQUdILFdBQVc7O0FBRTlDO0FBQ0E7QUFDQTtBQUNBO0FBQ0EsT0FBTyxNQUFNSSxXQUFXLEdBQUcsSUFBSTs7QUFFL0I7QUFDQSxPQUFPLFNBQVNDLFNBQVNBLENBQUNDLEdBQVMsRUFBVTtFQUMzQyxPQUFPckIsSUFBSSxDQUFDc0IsS0FBSyxDQUFDLENBQUNELEdBQUcsQ0FBQ1gsQ0FBQyxFQUFFLENBQUNXLEdBQUcsQ0FBQ1QsQ0FBQyxDQUFDO0FBQ25DO0FBUUEsTUFBTVcsSUFBYSxHQUFHO0VBQUViLENBQUMsRUFBRSxDQUFDO0VBQUVFLENBQUMsRUFBRTtBQUFFLENBQUM7QUFDcEMsTUFBTVksSUFBYSxHQUFHO0VBQUVkLENBQUMsRUFBRSxDQUFDLENBQUM7RUFBRUUsQ0FBQyxFQUFFO0FBQUUsQ0FBQztBQUNyQyxNQUFNYSxLQUFjLEdBQUc7RUFBRWYsQ0FBQyxFQUFFLENBQUM7RUFBRUUsQ0FBQyxFQUFFLENBQUM7QUFBRSxDQUFDO0FBQ3RDLE1BQU1jLEtBQWMsR0FBRztFQUFFaEIsQ0FBQyxFQUFFLENBQUM7RUFBRUUsQ0FBQyxFQUFFO0FBQUUsQ0FBQzs7QUFFckM7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0EsTUFBTWUsVUFBK0IsR0FBRztBQUN0QztBQUNBO0FBQ0E7QUFDQTtFQUFFQyxhQUFhLEVBQUUsZUFBZTtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxDQUFDLEdBQUc7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBSyxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQztBQUNsRjtBQUNBO0VBQUVLLGFBQWEsRUFBRSx3QkFBd0I7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsSUFBSTtJQUFFRSxDQUFDLEVBQUU7RUFBRSxDQUFDO0VBQUVrQixPQUFPLEVBQUVOO0FBQUssQ0FBQyxFQUN2RjtFQUFFSSxhQUFhLEVBQUUsb0JBQW9CO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVOO0FBQUssQ0FBQyxFQUNyRjtFQUFFSSxhQUFhLEVBQUUsYUFBYTtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFTjtBQUFLLENBQUMsRUFDOUU7RUFBRUksYUFBYSxFQUFFLGtCQUFrQjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFTjtBQUFLLENBQUMsRUFDbkY7RUFBRUksYUFBYSxFQUFFLG1CQUFtQjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFTjtBQUFLLENBQUM7QUFDcEY7QUFDQTtBQUNBO0FBQ0E7RUFBRUksYUFBYSxFQUFFLGNBQWM7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsSUFBSTtJQUFFRSxDQUFDLEVBQUU7RUFBRSxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQyxFQUM3RTtFQUFFSyxhQUFhLEVBQUUsdUJBQXVCO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQyxFQUN4RjtFQUFFSyxhQUFhLEVBQUUsc0JBQXNCO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQyxFQUN2RjtFQUFFSyxhQUFhLEVBQUUsaUJBQWlCO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQztBQUNsRjtBQUNBO0VBQUVLLGFBQWEsRUFBRSxtQkFBbUI7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQyxJQUFJO0lBQUVFLENBQUMsRUFBRTtFQUFFLENBQUM7RUFBRWtCLE9BQU8sRUFBRU47QUFBSyxDQUFDLEVBQ25GO0VBQUVJLGFBQWEsRUFBRSxrQkFBa0I7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQyxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFTjtBQUFLLENBQUMsRUFDcEY7RUFBRUksYUFBYSxFQUFFLHVCQUF1QjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxDQUFDLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVOO0FBQUssQ0FBQyxFQUN6RjtFQUFFSSxhQUFhLEVBQUUsbUJBQW1CO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLENBQUMsSUFBSTtJQUFFRSxDQUFDLEVBQUUsQ0FBQztFQUFHLENBQUM7RUFBRWtCLE9BQU8sRUFBRU47QUFBSyxDQUFDO0FBQ3JGO0FBQ0E7RUFBRUksYUFBYSxFQUFFLG9CQUFvQjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxDQUFDLElBQUk7SUFBRUUsQ0FBQyxFQUFFO0VBQUUsQ0FBQztFQUFFa0IsT0FBTyxFQUFFUDtBQUFLLENBQUMsRUFDcEY7RUFBRUssYUFBYSxFQUFFLGNBQWM7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQyxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFUDtBQUFLLENBQUMsRUFDaEY7RUFBRUssYUFBYSxFQUFFLGdCQUFnQjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxDQUFDLElBQUk7SUFBRUUsQ0FBQyxFQUFFLENBQUM7RUFBRyxDQUFDO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQyxFQUNsRjtFQUFFSyxhQUFhLEVBQUUsZ0JBQWdCO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLENBQUMsSUFBSTtJQUFFRSxDQUFDLEVBQUUsQ0FBQztFQUFHLENBQUM7RUFBRWtCLE9BQU8sRUFBRVA7QUFBSyxDQUFDLEVBQ2xGO0VBQUVLLGFBQWEsRUFBRSxtQkFBbUI7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQyxJQUFJO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUcsQ0FBQztFQUFFa0IsT0FBTyxFQUFFUDtBQUFLLENBQUM7QUFDckY7QUFDQTtBQUNBO0VBQUVLLGFBQWEsRUFBRSxlQUFlO0VBQUVDLFFBQVEsRUFBRTtJQUFFbkIsQ0FBQyxFQUFFLENBQUMsRUFBRTtJQUFFRSxDQUFDLEVBQUUsQ0FBQztFQUFLLENBQUM7RUFBRWtCLE9BQU8sRUFBRUo7QUFBTSxDQUFDLEVBQ2xGO0VBQUVFLGFBQWEsRUFBRSxvQkFBb0I7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQyxDQUFDO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUssQ0FBQztFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDdEY7RUFBRUUsYUFBYSxFQUFFLGdCQUFnQjtFQUFFQyxRQUFRLEVBQUU7SUFBRW5CLENBQUMsRUFBRSxDQUFDO0lBQUVFLENBQUMsRUFBRSxDQUFDO0VBQUssQ0FBQztFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDakY7RUFBRUUsYUFBYSxFQUFFLFVBQVU7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsRUFBRTtJQUFFRSxDQUFDLEVBQUUsQ0FBQztFQUFLLENBQUM7RUFBRWtCLE9BQU8sRUFBRUo7QUFBTSxDQUFDO0FBQzVFO0FBQ0E7QUFDQTtBQUNBO0VBQUVFLGFBQWEsRUFBRSxvQkFBb0I7RUFBRUMsUUFBUSxFQUFFO0lBQUVuQixDQUFDLEVBQUUsQ0FBQztJQUFFRSxDQUFDLEVBQUUsQ0FBQztFQUFLLENBQUM7RUFBRWtCLE9BQU8sRUFBRUw7QUFBTSxDQUFDLENBQ3RGO0FBRUQsU0FBU00sU0FBU0EsQ0FBQ0MsSUFBYyxFQUFtQjtFQUNsRCxNQUFNQyxXQUFXLEdBQUc1QyxlQUFlLENBQUMyQyxJQUFJLENBQUNKLGFBQWEsQ0FBQztFQUN2RCxJQUFJLENBQUNLLFdBQVcsRUFBRSxNQUFNLElBQUlDLEtBQUssQ0FBQyxpQ0FBaUNGLElBQUksQ0FBQ0osYUFBYSxFQUFFLENBQUM7RUFDeEYsTUFBTU8sSUFBSSxHQUFHO0lBQUV6QixDQUFDLEVBQUUsQ0FBQ3NCLElBQUksQ0FBQ0YsT0FBTyxDQUFDcEIsQ0FBQztJQUFFRSxDQUFDLEVBQUUsQ0FBQ29CLElBQUksQ0FBQ0YsT0FBTyxDQUFDbEI7RUFBRSxDQUFDO0VBQ3ZELE9BQU87SUFDTGdCLGFBQWEsRUFBRUksSUFBSSxDQUFDSixhQUFhO0lBQ2pDUSxJQUFJLEVBQUVILFdBQVcsQ0FBQ0csSUFBSTtJQUN0QkMsUUFBUSxFQUFFSixXQUFXLENBQUNJLFFBQVE7SUFDOUJSLFFBQVEsRUFBRTtNQUFFLEdBQUdHLElBQUksQ0FBQ0g7SUFBUyxDQUFDO0lBQzlCQyxPQUFPLEVBQUU7TUFBRSxHQUFHRSxJQUFJLENBQUNGO0lBQVEsQ0FBQztJQUM1QlEsVUFBVSxFQUFFO01BQ1Y1QixDQUFDLEVBQUVzQixJQUFJLENBQUNILFFBQVEsQ0FBQ25CLENBQUMsR0FBR3NCLElBQUksQ0FBQ0YsT0FBTyxDQUFDcEIsQ0FBQyxHQUFHLEdBQUc7TUFDekNFLENBQUMsRUFBRW9CLElBQUksQ0FBQ0gsUUFBUSxDQUFDakIsQ0FBQyxHQUFHb0IsSUFBSSxDQUFDRixPQUFPLENBQUNsQixDQUFDLEdBQUcsR0FBRztNQUN6QzJCLEdBQUcsRUFBRW5CLFNBQVMsQ0FBQ1ksSUFBSSxDQUFDRixPQUFPO0lBQzdCLENBQUM7SUFDRFUsVUFBVSxFQUFFO01BQ1Y5QixDQUFDLEVBQUVzQixJQUFJLENBQUNILFFBQVEsQ0FBQ25CLENBQUMsR0FBR3lCLElBQUksQ0FBQ3pCLENBQUMsSUFBSVEsbUJBQW1CLEdBQUcsR0FBRyxDQUFDO01BQ3pETixDQUFDLEVBQUVvQixJQUFJLENBQUNILFFBQVEsQ0FBQ2pCLENBQUMsR0FBR3VCLElBQUksQ0FBQ3ZCLENBQUMsSUFBSU0sbUJBQW1CLEdBQUcsR0FBRztJQUMxRDtFQUNGLENBQUM7QUFDSDtBQUVBLE9BQU8sTUFBTXVCLGlCQUE2QyxHQUFHZCxVQUFVLENBQUNlLEdBQUcsQ0FBQ1gsU0FBUyxDQUFDO0FBRXRGLE1BQU1ZLFVBQVUsR0FBRyxJQUFJQyxHQUFHLENBQUNILGlCQUFpQixDQUFDQyxHQUFHLENBQUN0QyxJQUFJLElBQUksQ0FBQ0EsSUFBSSxDQUFDd0IsYUFBYSxFQUFFeEIsSUFBSSxDQUFDLENBQUMsQ0FBQztBQUVyRixPQUFPLFNBQVN5QyxrQkFBa0JBLENBQUNqQixhQUFxQixFQUErQjtFQUNyRixPQUFPZSxVQUFVLENBQUNHLEdBQUcsQ0FBQ2xCLGFBQWEsQ0FBQztBQUN0Qzs7QUFFQTtBQUNBLE9BQU8sU0FBU21CLG9CQUFvQkEsQ0FBQ0MsVUFBa0IsRUFBVTtFQUMvRCxNQUFNQyxJQUFJLEdBQUdELFVBQVUsQ0FBQ0UsV0FBVyxDQUFDLENBQUMsQ0FBQ0MsT0FBTyxDQUFDLFNBQVMsRUFBRSxFQUFFLENBQUMsQ0FBQ0EsT0FBTyxDQUFDLGFBQWEsRUFBRSxHQUFHLENBQUMsQ0FBQ0EsT0FBTyxDQUFDLFVBQVUsRUFBRSxFQUFFLENBQUM7RUFDaEgsT0FBTyxNQUFNRixJQUFJLElBQUksT0FBTyxFQUFFO0FBQ2hDOztBQUVBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQSxPQUFPLE1BQU1HLGFBQXdFLEdBQUcsQ0FDdEY7RUFBRTFDLENBQUMsRUFBRSxFQUFFO0VBQUVFLENBQUMsRUFBRSxDQUFDLElBQUk7RUFBRWtCLE9BQU8sRUFBRUo7QUFBTSxDQUFDLEVBQ25DO0VBQUVoQixDQUFDLEVBQUUsRUFBRTtFQUFFRSxDQUFDLEVBQUUsQ0FBQyxJQUFJO0VBQUVrQixPQUFPLEVBQUVKO0FBQU0sQ0FBQyxFQUNuQztFQUFFaEIsQ0FBQyxFQUFFLEVBQUU7RUFBRUUsQ0FBQyxFQUFFLENBQUMsSUFBSTtFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDbkM7RUFBRWhCLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRUUsQ0FBQyxFQUFFLENBQUMsSUFBSTtFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDcEM7RUFBRWhCLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRUUsQ0FBQyxFQUFFLENBQUMsSUFBSTtFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDcEM7RUFBRWhCLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRUUsQ0FBQyxFQUFFLENBQUMsSUFBSTtFQUFFa0IsT0FBTyxFQUFFSjtBQUFNLENBQUMsRUFDcEM7RUFBRWhCLENBQUMsRUFBRSxJQUFJO0VBQUVFLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRWtCLE9BQU8sRUFBRU47QUFBSyxDQUFDLEVBQ2xDO0VBQUVkLENBQUMsRUFBRSxJQUFJO0VBQUVFLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRWtCLE9BQU8sRUFBRU47QUFBSyxDQUFDLEVBQ2xDO0VBQUVkLENBQUMsRUFBRSxJQUFJO0VBQUVFLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRWtCLE9BQU8sRUFBRU47QUFBSyxDQUFDLEVBQ2xDO0VBQUVkLENBQUMsRUFBRSxDQUFDLElBQUk7RUFBRUUsQ0FBQyxFQUFFLENBQUMsRUFBRTtFQUFFa0IsT0FBTyxFQUFFUDtBQUFLLENBQUMsRUFDbkM7RUFBRWIsQ0FBQyxFQUFFLENBQUMsSUFBSTtFQUFFRSxDQUFDLEVBQUUsQ0FBQyxFQUFFO0VBQUVrQixPQUFPLEVBQUVQO0FBQUssQ0FBQyxFQUNuQztFQUFFYixDQUFDLEVBQUUsQ0FBQyxJQUFJO0VBQUVFLENBQUMsRUFBRSxDQUFDLEVBQUU7RUFBRWtCLE9BQU8sRUFBRVA7QUFBSyxDQUFDLENBQ3BDO0FBRUQsT0FBTyxNQUFNOEIsa0JBQWtCLEdBQUdELGFBQWEsQ0FBQ0UsTUFBTTs7QUFFdEQ7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQSxPQUFPLFNBQVNDLGVBQWVBLENBQzdCM0IsYUFBcUIsRUFDckJRLElBQVksRUFDWkMsUUFBNkIsRUFDN0JtQixTQUFrQixFQUNEO0VBQ2pCLElBQUlDLElBQUksR0FBR0wsYUFBYSxDQUFDLENBQUMsQ0FBQztFQUMzQixJQUFJSSxTQUFTLElBQUksSUFBSSxJQUFJRSxNQUFNLENBQUNDLFFBQVEsQ0FBQ0gsU0FBUyxDQUFDLElBQUlBLFNBQVMsSUFBSSxDQUFDLEVBQUU7SUFDckVDLElBQUksR0FBR0wsYUFBYSxDQUFDcEQsSUFBSSxDQUFDNEQsS0FBSyxDQUFDSixTQUFTLENBQUMsR0FBR0osYUFBYSxDQUFDRSxNQUFNLENBQUM7RUFDcEUsQ0FBQyxNQUFNO0lBQ0wsSUFBSU8sSUFBSSxHQUFHLENBQUM7SUFDWixLQUFLLElBQUlDLENBQUMsR0FBRyxDQUFDLEVBQUVBLENBQUMsR0FBR2xDLGFBQWEsQ0FBQzBCLE1BQU0sRUFBRVEsQ0FBQyxFQUFFLEVBQUVELElBQUksR0FBSUEsSUFBSSxHQUFHLEVBQUUsR0FBR2pDLGFBQWEsQ0FBQ21DLFVBQVUsQ0FBQ0QsQ0FBQyxDQUFDLEtBQU0sQ0FBQztJQUNyR0wsSUFBSSxHQUFHTCxhQUFhLENBQUNTLElBQUksR0FBR1QsYUFBYSxDQUFDRSxNQUFNLENBQUM7RUFDbkQ7RUFDQSxNQUFNekIsUUFBUSxHQUFHO0lBQUVuQixDQUFDLEVBQUUrQyxJQUFJLENBQUMvQyxDQUFDO0lBQUVFLENBQUMsRUFBRTZDLElBQUksQ0FBQzdDO0VBQUUsQ0FBQztFQUN6QyxNQUFNa0IsT0FBTyxHQUFHO0lBQUUsR0FBRzJCLElBQUksQ0FBQzNCO0VBQVEsQ0FBQztFQUNuQyxNQUFNSyxJQUFJLEdBQUc7SUFBRXpCLENBQUMsRUFBRSxDQUFDb0IsT0FBTyxDQUFDcEIsQ0FBQztJQUFFRSxDQUFDLEVBQUUsQ0FBQ2tCLE9BQU8sQ0FBQ2xCO0VBQUUsQ0FBQztFQUM3QyxPQUFPO0lBQ0xnQixhQUFhO0lBQ2JRLElBQUk7SUFDSkMsUUFBUTtJQUNSUixRQUFRO0lBQ1JDLE9BQU87SUFDUFEsVUFBVSxFQUFFO01BQ1Y1QixDQUFDLEVBQUVtQixRQUFRLENBQUNuQixDQUFDLEdBQUdvQixPQUFPLENBQUNwQixDQUFDLEdBQUcsR0FBRztNQUMvQkUsQ0FBQyxFQUFFaUIsUUFBUSxDQUFDakIsQ0FBQyxHQUFHa0IsT0FBTyxDQUFDbEIsQ0FBQyxHQUFHLEdBQUc7TUFDL0IyQixHQUFHLEVBQUVuQixTQUFTLENBQUNVLE9BQU87SUFDeEIsQ0FBQztJQUNEVSxVQUFVLEVBQUU7TUFDVjlCLENBQUMsRUFBRW1CLFFBQVEsQ0FBQ25CLENBQUMsR0FBR3lCLElBQUksQ0FBQ3pCLENBQUMsSUFBSVEsbUJBQW1CLEdBQUcsR0FBRyxDQUFDO01BQ3BETixDQUFDLEVBQUVpQixRQUFRLENBQUNqQixDQUFDLEdBQUd1QixJQUFJLENBQUN2QixDQUFDLElBQUlNLG1CQUFtQixHQUFHLEdBQUc7SUFDckQ7RUFDRixDQUFDO0FBQ0g7QUFFQSxNQUFNOEMsYUFBYSxHQUFHLElBQUlDLEdBQUcsQ0FBQ3hCLGlCQUFpQixDQUFDQyxHQUFHLENBQUN0QyxJQUFJLElBQUlBLElBQUksQ0FBQ3dCLGFBQWEsQ0FBQyxDQUFDO0FBQ2hGLElBQUlzQyxZQUFzQyxHQUFHLElBQUk7QUFFakQsT0FBTyxTQUFTQyxtQkFBbUJBLENBQUMvRCxJQUFxQixFQUFtQjtFQUMxRXVDLFVBQVUsQ0FBQ3lCLEdBQUcsQ0FBQ2hFLElBQUksQ0FBQ3dCLGFBQWEsRUFBRXhCLElBQUksQ0FBQztFQUN4QzhELFlBQVksR0FBRyxJQUFJO0VBQ25CLE9BQU85RCxJQUFJO0FBQ2I7O0FBRUE7QUFDQTtBQUNBO0FBQ0EsT0FBTyxTQUFTaUUsWUFBWUEsQ0FBQSxFQUFzQjtFQUNoRCxJQUFJSCxZQUFZLEtBQUssSUFBSSxFQUFFO0lBQ3pCQSxZQUFZLEdBQUcsQ0FBQyxHQUFHdkIsVUFBVSxDQUFDMkIsTUFBTSxDQUFDLENBQUMsQ0FBQyxDQUFDQyxNQUFNLENBQUNuRSxJQUFJLElBQUksQ0FBQzRELGFBQWEsQ0FBQ1EsR0FBRyxDQUFDcEUsSUFBSSxDQUFDd0IsYUFBYSxDQUFDLENBQUM7RUFDaEc7RUFDQSxPQUFPc0MsWUFBWTtBQUNyQjs7QUFFQTtBQUNBLE9BQU8sU0FBU08sbUJBQW1CQSxDQUFBLEVBQVk7RUFDN0MsSUFBSWhDLGlCQUFpQixDQUFDYSxNQUFNLEtBQUtsRSxZQUFZLENBQUNrRSxNQUFNLEVBQUUsT0FBTyxLQUFLO0VBQ2xFLE9BQU9sRSxZQUFZLENBQUNzRixLQUFLLENBQUN6QyxXQUFXLElBQUlVLFVBQVUsQ0FBQzZCLEdBQUcsQ0FBQ3ZDLFdBQVcsQ0FBQzBDLEVBQUUsQ0FBQyxDQUFDO0FBQzFFOztBQUVBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQSxPQUFPLFNBQVNDLGNBQWNBLENBQzVCeEUsSUFBcUIsRUFDckJDLElBQXVCLEVBQ1A7RUFDaEIsTUFBTThCLElBQUksR0FBRztJQUFFekIsQ0FBQyxFQUFFLENBQUNOLElBQUksQ0FBQzBCLE9BQU8sQ0FBQ3BCLENBQUM7SUFBRUUsQ0FBQyxFQUFFLENBQUNSLElBQUksQ0FBQzBCLE9BQU8sQ0FBQ2xCO0VBQUUsQ0FBQztFQUN2RCxNQUFNaUUsUUFBUSxHQUFHM0QsbUJBQW1CLEdBQUdiLElBQUksQ0FBQ1EsS0FBSyxHQUFHLENBQUM7RUFDckQsT0FBTztJQUNMSCxDQUFDLEVBQUVOLElBQUksQ0FBQ3lCLFFBQVEsQ0FBQ25CLENBQUMsR0FBR3lCLElBQUksQ0FBQ3pCLENBQUMsR0FBR21FLFFBQVE7SUFDdENDLENBQUMsRUFBRTNELFdBQVc7SUFDZFAsQ0FBQyxFQUFFUixJQUFJLENBQUN5QixRQUFRLENBQUNqQixDQUFDLEdBQUd1QixJQUFJLENBQUN2QixDQUFDLEdBQUdpRSxRQUFRO0lBQ3RDdEMsR0FBRyxFQUFFdkMsSUFBSSxDQUFDc0IsS0FBSyxDQUFDbEIsSUFBSSxDQUFDMEIsT0FBTyxDQUFDcEIsQ0FBQyxFQUFFTixJQUFJLENBQUMwQixPQUFPLENBQUNsQixDQUFDO0VBQ2hELENBQUM7QUFDSDtBQUVBLE9BQU8sU0FBU21FLFlBQVlBLENBQzFCM0UsSUFBcUIsRUFDckJDLElBQXVCLEVBQ3ZCRSxLQUFXLEVBQ0w7RUFDTixNQUFNeUUsU0FBUyxHQUFHSixjQUFjLENBQUN4RSxJQUFJLEVBQUVDLElBQUksQ0FBQztFQUM1QyxNQUFNNEUsR0FBRyxHQUFHakYsSUFBSSxDQUFDaUYsR0FBRyxDQUFDRCxTQUFTLENBQUN6QyxHQUFHLENBQUM7RUFDbkMsTUFBTTJDLEdBQUcsR0FBR2xGLElBQUksQ0FBQ2tGLEdBQUcsQ0FBQ0YsU0FBUyxDQUFDekMsR0FBRyxDQUFDO0VBQ25DLE9BQU87SUFDTDdCLENBQUMsRUFBRXNFLFNBQVMsQ0FBQ3RFLENBQUMsR0FBR0gsS0FBSyxDQUFDRyxDQUFDLEdBQUd1RSxHQUFHLEdBQUcxRSxLQUFLLENBQUNLLENBQUMsR0FBR3NFLEdBQUc7SUFDOUN0RSxDQUFDLEVBQUVvRSxTQUFTLENBQUNwRSxDQUFDLEdBQUdMLEtBQUssQ0FBQ0csQ0FBQyxHQUFHd0UsR0FBRyxHQUFHM0UsS0FBSyxDQUFDSyxDQUFDLEdBQUdxRTtFQUM3QyxDQUFDO0FBQ0g7QUFFQSxPQUFPLFNBQVN6RSxZQUFZQSxDQUMxQkosSUFBcUIsRUFDckJDLElBQXVCLEVBQ3ZCQyxLQUFXLEVBQ0w7RUFDTixNQUFNMEUsU0FBUyxHQUFHSixjQUFjLENBQUN4RSxJQUFJLEVBQUVDLElBQUksQ0FBQztFQUM1QyxNQUFNNEUsR0FBRyxHQUFHakYsSUFBSSxDQUFDaUYsR0FBRyxDQUFDRCxTQUFTLENBQUN6QyxHQUFHLENBQUM7RUFDbkMsTUFBTTJDLEdBQUcsR0FBR2xGLElBQUksQ0FBQ2tGLEdBQUcsQ0FBQ0YsU0FBUyxDQUFDekMsR0FBRyxDQUFDO0VBQ25DLE1BQU00QyxFQUFFLEdBQUc3RSxLQUFLLENBQUNJLENBQUMsR0FBR3NFLFNBQVMsQ0FBQ3RFLENBQUM7RUFDaEMsTUFBTTBFLEVBQUUsR0FBRzlFLEtBQUssQ0FBQ00sQ0FBQyxHQUFHb0UsU0FBUyxDQUFDcEUsQ0FBQztFQUNoQyxPQUFPO0lBQ0xGLENBQUMsRUFBRXlFLEVBQUUsR0FBR0YsR0FBRyxHQUFHRyxFQUFFLEdBQUdGLEdBQUc7SUFDdEJ0RSxDQUFDLEVBQUV1RSxFQUFFLEdBQUdELEdBQUcsR0FBR0UsRUFBRSxHQUFHSDtFQUNyQixDQUFDO0FBQ0g7O0FBRUE7QUFDQSxPQUFPLFNBQVNJLGdCQUFnQkEsQ0FDOUJqRixJQUFxQixFQUNyQkMsSUFBc0MsRUFDc0I7RUFDNUQsTUFBTWlGLE1BQU0sR0FBRyxHQUFHO0VBQ2xCLE1BQU1OLFNBQVMsR0FBR0osY0FBYyxDQUFDeEUsSUFBSSxFQUFFQyxJQUFJLENBQUM7RUFDNUMsTUFBTTRFLEdBQUcsR0FBR2pGLElBQUksQ0FBQ1MsR0FBRyxDQUFDVCxJQUFJLENBQUNpRixHQUFHLENBQUNELFNBQVMsQ0FBQ3pDLEdBQUcsQ0FBQyxDQUFDO0VBQzdDLE1BQU0yQyxHQUFHLEdBQUdsRixJQUFJLENBQUNTLEdBQUcsQ0FBQ1QsSUFBSSxDQUFDa0YsR0FBRyxDQUFDRixTQUFTLENBQUN6QyxHQUFHLENBQUMsQ0FBQztFQUM3QyxNQUFNZ0QsS0FBSyxHQUFJbEYsSUFBSSxDQUFDTSxLQUFLLEdBQUcsQ0FBQyxHQUFJc0UsR0FBRyxHQUFJNUUsSUFBSSxDQUFDUSxLQUFLLEdBQUcsQ0FBQyxHQUFJcUUsR0FBRyxHQUFHSSxNQUFNO0VBQ3RFLE1BQU1FLEtBQUssR0FBSW5GLElBQUksQ0FBQ00sS0FBSyxHQUFHLENBQUMsR0FBSXVFLEdBQUcsR0FBSTdFLElBQUksQ0FBQ1EsS0FBSyxHQUFHLENBQUMsR0FBSW9FLEdBQUcsR0FBR0ssTUFBTTtFQUN0RSxPQUFPO0lBQ0wvRixJQUFJLEVBQUV5RixTQUFTLENBQUN0RSxDQUFDLEdBQUc2RSxLQUFLO0lBQ3pCL0YsSUFBSSxFQUFFd0YsU0FBUyxDQUFDdEUsQ0FBQyxHQUFHNkUsS0FBSztJQUN6QjlGLElBQUksRUFBRXVGLFNBQVMsQ0FBQ3BFLENBQUMsR0FBRzRFLEtBQUs7SUFDekI5RixJQUFJLEVBQUVzRixTQUFTLENBQUNwRSxDQUFDLEdBQUc0RTtFQUN0QixDQUFDO0FBQ0g7O0FBRUE7QUFDQSxPQUFPLFNBQVNDLGdCQUFnQkEsQ0FDOUIvRSxDQUFTLEVBQ1RFLENBQVMsRUFDVDhFLE1BQU0sR0FBRyxHQUFHLEVBQ1pDLEtBQWlDLEdBQUdsRCxpQkFBaUIsRUFDN0I7RUFDeEIsSUFBSW1ELElBQTRCLEdBQUcsSUFBSTtFQUN2QyxJQUFJQyxRQUFRLEdBQUdILE1BQU07RUFDckIsS0FBSyxNQUFNdEYsSUFBSSxJQUFJdUYsS0FBSyxFQUFFO0lBQ3hCLE1BQU1HLENBQUMsR0FBRzlGLElBQUksQ0FBQytGLEtBQUssQ0FBQ3JGLENBQUMsR0FBR04sSUFBSSxDQUFDeUIsUUFBUSxDQUFDbkIsQ0FBQyxFQUFFRSxDQUFDLEdBQUdSLElBQUksQ0FBQ3lCLFFBQVEsQ0FBQ2pCLENBQUMsQ0FBQztJQUM5RCxJQUFJa0YsQ0FBQyxHQUFHRCxRQUFRLEVBQUU7TUFBRUQsSUFBSSxHQUFHeEYsSUFBSTtNQUFFeUYsUUFBUSxHQUFHQyxDQUFDO0lBQUM7RUFDaEQ7RUFDQSxPQUFPRixJQUFJO0FBQ2I7O0FBRUE7QUFDQSxPQUFPLFNBQVNJLFdBQVdBLENBQUM1RixJQUFxQixFQUFFTSxDQUFTLEVBQUVFLENBQVMsRUFBVztFQUNoRixPQUFPWixJQUFJLENBQUMrRixLQUFLLENBQUNyRixDQUFDLEdBQUdOLElBQUksQ0FBQ29DLFVBQVUsQ0FBQzlCLENBQUMsRUFBRUUsQ0FBQyxHQUFHUixJQUFJLENBQUNvQyxVQUFVLENBQUM1QixDQUFDLENBQUMsSUFBSSxHQUFHO0FBQ3hFIiwiaWdub3JlTGlzdCI6W119