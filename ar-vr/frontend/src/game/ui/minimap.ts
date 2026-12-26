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
  { x1: 48, z1: 13, x2: 48, z2: -84 }, // East Avenue
  { x1: -48, z1: 13, x2: -48, z2: -84 }, // West Avenue
  { x1: -52, z1: -84, x2: 52, z2: -84 }, // North Avenue
  { x1: -48, z1: -24, x2: 48, z2: -24 }, // connector street
]

/** Destination door points for map dots. */
export const MAP_DESTINATIONS: readonly { id: string; x: number; z: number }[] =
  DESTINATION_SITES.map(site => ({ id: site.destinationId, x: site.entrance.x, z: site.entrance.z }))

/** World-to-canvas transform fitting CITY_BOUNDS with padding (north up).
 *  Points inside a venue lot beyond the street rect clamp to the map edge
 *  instead of drawing off-canvas. */
export function minimapPoint(x: number, z: number, width: number, height: number, padding = 6): MapPoint {
  const spanX = CITY_BOUNDS.maxX - CITY_BOUNDS.minX
  const spanZ = CITY_BOUNDS.maxZ - CITY_BOUNDS.minZ
  const scale = Math.min((width - padding * 2) / spanX, (height - padding * 2) / spanZ)
  const rawX = width / 2 + (x - (CITY_BOUNDS.minX + CITY_BOUNDS.maxX) / 2) * scale
  const rawY = height / 2 + (z - (CITY_BOUNDS.minZ + CITY_BOUNDS.maxZ) / 2) * scale
  return {
    x: Math.max(padding, Math.min(width - padding, rawX)),
    y: Math.max(padding, Math.min(height - padding, rawY)),
  }
}
