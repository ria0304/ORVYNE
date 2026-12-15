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
 */
import {
  buildCityNetwork, nextCityWaypoint, planCityPath,
  type CityNetworkPlan, type CityPoint, type CityRouteGuide,
} from '../../lib/cityNetwork'
import { DESTINATION_SITES } from './destinations'

let cached: CityNetworkPlan | null = null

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

export interface CityRoute {
  guide: CityRouteGuide
  /** Street-following path points from `from` to the exact entrance. */
  path: { x: number; z: number }[]
}

/** Route from a live position to a destination door over the street grid. */
export function cityRouteTo(from: CityPoint, destinationId: string): CityRoute | null {
  const plan = laneCityNetwork()
  const guide = nextCityWaypoint(from, destinationId, plan)
  if (!guide) return null
  const path = planCityPath(from, destinationId, plan).map(point => ({ x: point.x, z: point.z }))
  return { guide, path }
}

/** Test hook: drop the cached plan (sites are module-constant, so this is inert in play). */
export function resetLaneCityNetwork(): void {
  cached = null
}
