import { CITY_BOUNDS, DESTINATION_SITES } from '../world/destinations'

/**
 * Minimap geometry (R2 B4): the HUD map used to draw only the Lane centre
 * line, cropping the whole avenue district out of view. These pure helpers
 * fit the full CITY_BOUNDS rectangle (roads + all 24 destination doors)
 * into the minimap canvas so the expanded city is navigable at a glance.
 */

export interface MapPoint { x: number; y: number }

/** Road centrelines in world XZ (avenues, connectors, the Lane). */
export const MAP_ROADS: readonly { x1: number; z1: number; x2: number; z2: number }[] = [
  { x1: 0, z1: 11, x2: 0, z2: -31 }, // the Lane (home porch to Studio 12)
  { x1: 24, z1: 8, x2: 24, z2: -52 }, // East Avenue
  { x1: -24, z1: 8, x2: -24, z2: -52 }, // West Avenue
  { x1: -28, z1: -52, x2: 28, z2: -52 }, // North Avenue
  { x1: -24, z1: -24, x2: 24, z2: -24 }, // connector street
]

/** Destination door points for map dots. */
export const MAP_DESTINATIONS: readonly { id: string; x: number; z: number }[] =
  DESTINATION_SITES.map(site => ({ id: site.destinationId, x: site.entrance.x, z: site.entrance.z }))

/** World-to-canvas transform fitting CITY_BOUNDS with padding (north up). */
export function minimapPoint(x: number, z: number, width: number, height: number, padding = 6): MapPoint {
  const spanX = CITY_BOUNDS.maxX - CITY_BOUNDS.minX
  const spanZ = CITY_BOUNDS.maxZ - CITY_BOUNDS.minZ
  const scale = Math.min((width - padding * 2) / spanX, (height - padding * 2) / spanZ)
  return {
    x: width / 2 + (x - (CITY_BOUNDS.minX + CITY_BOUNDS.maxX) / 2) * scale,
    y: height / 2 + (z - (CITY_BOUNDS.minZ + CITY_BOUNDS.maxZ) / 2) * scale,
  }
}
