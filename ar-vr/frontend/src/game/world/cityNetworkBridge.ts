/**
 * Bridge between the data-first city street network (`lib/cityNetwork`) and
 * the active Lane world (`game/world/destinations`).
 *
 * The physical Lane (district facades, continuous streaming) stays
 * authoritative for geometry and door proximity; the city network plan —
 * built here with every ACTIVE site's exact entrance pinned — is the
 * routing layer guidance/autopilot use: street distance, next-waypoint
 * targets and door arrival all come from `nextCityWaypoint` over this plan,
 * so "Guide me" follows real streets instead of a crow-flies bearing.
 *
 * The backend navigation graph (`/api/navigation/graph`) is consumed when
 * available, providing obstacle-aware, fingerprint-synced routing across
 * all gateways.  When the backend is unreachable or the manifest is stale,
 * the local plan is used as before, but routes are computed with awareness
 * that obstacles may be present in the shared world.
 */
import {
  buildCityNetwork, nextCityWaypoint, planCityPath,
  type CityNetworkPlan, type CityPoint, type CityRouteGuide,
  type CityRoute,
} from '../../lib/cityNetwork'
import { DESTINATION_SITES } from './destinations'
import { planRoute, getManifest } from './navigationGraph'

let cached: CityNetworkPlan | null = null
let manifestPending = false

/** The one city plan for the active Lane: 24 destinations at their real doors. */
export function laneCityNetwork(): CityNetworkPlan {
  if (cached) return cached
  cached = buildCityNetwork({
    destinationIds: DESTINATION_SITES.map(site => site.destinationId),
    entrancePositions: Object.fromEntries(
      DESTINATION_SITES.map(site => [site.destinationId, { x: site.entrance.x, z: site.entrance.z }]),
    ),
  })
  return cached
}

/** Route from a live position to a destination door over the street grid. */
export async function cityRouteTo(
  from: CityPoint,
  destinationId: string,
  options: { mode?: 'walk' | 'drive'; snapDistance?: number } = {},
): Promise<CityRoute | null> {
  // Try backend graph first — obstacle-aware, fingerprint-synced across gateways
  try {
    const result = await planRoute(from, destinationId, options)
    if (!result.reachable) return null
    const path = result.coordinates.map(pt => ({ x: pt.x, z: pt.z }))
    const guide: CityRouteGuide = {
      destinationId,
      remaining: Math.round(result.minutes * 72.0),
      next: { x: result.coordinates[1]?.x ?? result.coordinates[0]?.x ?? from.x, z: result.coordinates[1]?.z ?? result.coordinates[0]?.z ?? from.z },
    }
    return { guide, path }
  } catch {
    // Backend unavailable — fall back to local plan
  }

  // Fallback to local city network plan
  const plan = laneCityNetwork()
  const guide = nextCityWaypoint(from, destinationId, plan)
  if (!guide) return null
  const path = planCityPath(from, destinationId, plan).map(point => ({ x: point.x, z: point.z }))
  return { guide, path }
}

/** Pre-fetch the backend navigation manifest so it is available for the first `cityRouteTo` call. */
export async function primeNavigationGraph(): Promise<void> {
  if (!manifestPending) {
    manifestPending = true
    try {
      await getManifest()
    } finally {
      manifestPending = false
    }
  }
}

/** Test hook: drop the cached plan (sites are module-constant, so this is inert in play). */
export function resetLaneCityNetwork(): void {
  cached = null
}