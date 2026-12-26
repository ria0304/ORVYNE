/**
 * Parking zones (Agent 2 / A2) — frontend mirror of backend
 * ``app/vehicle_rules.py`` PARKING_ZONES. Keep the two in sync: the server
 * validates/snaps to the same rectangles this module uses locally.
 */
export interface ParkingZone { name: string; minX: number; maxX: number; minZ: number; maxZ: number }

export const PARKING_ZONES: ParkingZone[] = [
  { name: 'lane-curb-west', minX: -60, maxX: -40, minZ: -40, maxZ: 40 },
  { name: 'lane-curb-east', minX: 40, maxX: 60, minZ: -40, maxZ: 40 },
  { name: 'plaza-bay', minX: -12, maxX: 12, minZ: 18, maxZ: 30 },
  { name: 'cafe-forecourt', minX: -30, maxX: -14, minZ: 14, maxZ: 26 },
  { name: 'market-bay', minX: 14, maxX: 30, minZ: 14, maxZ: 26 },
  { name: 'home-dock', minX: -8, maxX: 8, minZ: -30, maxZ: -18 },
  { name: 'cruiser-home', minX: 0, maxX: 8, minZ: -10, maxZ: -4 },
  // Fallback road network: outdoor Lane streets are parkable; named bays above win by order.
  { name: 'lane-streets', minX: -58, maxX: 58, minZ: -58, maxZ: 58 },
  // Avenue stretch of the seamless street network (CITY_BOUNDS extends to
  // z=-96): parking on the avenues between the Lane and the city must not
  // snap back into the Lane square.
  { name: 'avenues', minX: -62, maxX: 62, minZ: -96, maxZ: 21.5 },
]

export function parkingZoneAt(x: number, z: number): string | null {
  for (const zone of PARKING_ZONES) {
    if (x >= zone.minX && x <= zone.maxX && z >= zone.minZ && z <= zone.maxZ) return zone.name
  }
  return null
}

export function isValidParking(x: number, z: number): boolean {
  return parkingZoneAt(x, z) !== null
}

/** Clamp a stop position into the nearest valid parking zone (auto-park). */
export function nearestParking(x: number, z: number): { x: number; z: number } {
  if (isValidParking(x, z)) return { x, z }
  let best: { x: number; z: number; d: number } | null = null
  for (const zone of PARKING_ZONES) {
    const cx = Math.max(zone.minX, Math.min(zone.maxX, x))
    const cz = Math.max(zone.minZ, Math.min(zone.maxZ, z))
    const d = Math.hypot(cx - x, cz - z)
    if (!best || d < best.d) best = { x: cx, z: cz, d }
  }
  return best ? { x: best.x, z: best.z } : { x, z }
}

/** Pedestrian braking: true when a pedestrian is directly ahead within radius. */
export function pedestrianAhead(
  vehicle: { x: number; z: number; yaw: number },
  pedestrians: readonly { x: number; z: number }[],
  lookaheadM = 6,
  corridorHalfWidthM = 1.6,
): boolean {
  const fx = -Math.sin(vehicle.yaw)
  const fz = -Math.cos(vehicle.yaw)
  for (const ped of pedestrians) {
    const dx = ped.x - vehicle.x
    const dz = ped.z - vehicle.z
    const ahead = dx * fx + dz * fz
    if (ahead < 0 || ahead > lookaheadM) continue
    const side = Math.abs(dx * fz - dz * fx)
    if (side <= corridorHalfWidthM) return true
  }
  return false
}
