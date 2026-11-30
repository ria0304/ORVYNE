import * as THREE from 'three'
import type { WallCollider } from './collision'
import type { StationKind } from './furniture'

export type VenueId = 'wya-boutique' | 'tryon-studio' | 'velaris-atelier' | 'artisan-plaza'

export interface DistrictVenue {
  id: VenueId
  label: string
  station: StationKind | null
  position: { x: number; z: number }
  color: number
  accent: number
}

export const DISTRICT_VENUES: DistrictVenue[] = [
  { id: 'wya-boutique', label: 'WYA Flagship Boutique', station: 'wardrobe', position: { x: -20, z: -18 }, color: 0x3b2f4a, accent: 0xc084fc },
  { id: 'velaris-atelier', label: 'VELARIS Atelier', station: 'display case', position: { x: 0, z: -24 }, color: 0x2c2a35, accent: 0xfbbf24 },
  { id: 'tryon-studio', label: 'TryOn Fitting Studio', station: 'fitting-room', position: { x: 20, z: -18 }, color: 0x332b38, accent: 0xf472b6 },
  { id: 'artisan-plaza', label: 'Artisan Plaza', station: 'decorative workshop', position: { x: 22, z: 12 }, color: 0x27362e, accent: 0x34d399 },
]

export const CRUISER_DOCK_POSITION = { x: 11, z: 12 }

export function createDistrict(homeBounds?: THREE.Box3 | null): {
  group: THREE.Group
  venues: DistrictVenue[]
  colliders: WallCollider[]
  cruiserMesh: THREE.Group
  dispose: () => void
} {
  const group = new THREE.Group()
  group.name = 'orvyne-district'

  // Offset venues safely outside any large BATISSE floor plan
  const minClear = homeBounds && !homeBounds.isEmpty()
    ? Math.max(18, Math.ceil(Math.max(
        Math.abs(homeBounds.min.x), Math.abs(homeBounds.max.x),
        Math.abs(homeBounds.min.z), Math.abs(homeBounds.max.z),
      ) + 8))
    : 20
  const scale = minClear / 20
  const venues = DISTRICT_VENUES.map(v => ({
    ...v,
    position: { x: Math.round(v.position.x * scale), z: Math.round(v.position.z * scale) },
  }))

  // Asphalt street loop & sidewalk
  const roadMat = new THREE.MeshStandardMaterial({ color: 0x1e2430, roughness: 0.9 })
  const walkMat = new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.85 })
  const roadLoop = new THREE.Mesh(new THREE.RingGeometry(minClear - 4, minClear + 1, 4), roadMat)
  roadLoop.rotation.x = -Math.PI / 2
  roadLoop.rotation.z = Math.PI / 4
  roadLoop.position.y = -0.01
  roadLoop.receiveShadow = true
  group.add(roadLoop)

  // Low-poly trees & street lamps along the avenue
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.9 })
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x2d6a4f, roughness: 0.8 })
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.5 })
  const bulbMat = new THREE.MeshStandardMaterial({ color: 0xfde68a, emissive: 0xf59e0b, emissiveIntensity: 0.6 })

  for (const [tx, tz] of [[-14, 14], [-14, -10], [14, -10], [-10, -22], [10, -22]]) {
    const x = tx * scale
    const z = tz * scale
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.24, 1.4, 8), trunkMat)
    trunk.position.set(x, 0.7, z)
    const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.1, 2.2, 7), leafMat)
    canopy.position.set(x, 2.2, z)
    canopy.castShadow = true
    group.add(trunk, canopy)

    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 3.2, 8), poleMat)
    pole.position.set(x + 2, 1.6, z)
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.18, 10, 10), bulbMat)
    bulb.position.set(x + 2, 3.3, z)
    group.add(pole, bulb)
  }

  // Build the 4 stylized venue pavilions + exterior wall colliders
  const colliders: WallCollider[] = []
  for (const venue of venues) {
    const pad = new THREE.Mesh(new THREE.BoxGeometry(6.4, 0.12, 5.4), walkMat)
    pad.position.set(venue.position.x, 0.05, venue.position.z)
    pad.receiveShadow = true
    const body = new THREE.Mesh(
      new THREE.BoxGeometry(5.4, 3.4, 4.4),
      new THREE.MeshStandardMaterial({ color: venue.color, roughness: 0.75 }),
    )
    body.position.set(venue.position.x, 1.75, venue.position.z)
    body.castShadow = true
    body.receiveShadow = true
    const sign = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.45, 0.2),
      new THREE.MeshStandardMaterial({ color: venue.accent, emissive: venue.accent, emissiveIntensity: 0.55 }),
    )
    sign.position.set(venue.position.x, 3.1, venue.position.z + 2.25)
    body.userData.venueId = venue.id
    sign.userData.venueId = venue.id
    group.add(pad, body, sign)
    colliders.push({
      ax: venue.position.x - 2.6,
      az: venue.position.z,
      bx: venue.position.x + 2.6,
      bz: venue.position.z,
      r: 2.2,
    })
  }

  // Personal E-Cruiser parked on driveway pad
  const cruiserMesh = new THREE.Group()
  cruiserMesh.name = 'personal-cruiser'
  cruiserMesh.position.set(CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z)
  const chassis = new THREE.Mesh(
    new THREE.BoxGeometry(1.1, 0.35, 2.2),
    new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.6, roughness: 0.3 }),
  )
  chassis.position.y = 0.35
  const trim = new THREE.Mesh(
    new THREE.BoxGeometry(1.14, 0.08, 2.0),
    new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x38bdf8, emissiveIntensity: 0.5 }),
  )
  trim.position.y = 0.48
  const wheelMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.8 })
  for (const [wx, wz] of [[-0.55, 0.75], [0.55, 0.75], [-0.55, -0.75], [0.55, -0.75]]) {
    const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.24, 0.24, 0.16, 12), wheelMat)
    wheel.rotation.z = Math.PI / 2
    wheel.position.set(wx, 0.24, wz)
    cruiserMesh.add(wheel)
  }
  cruiserMesh.add(chassis, trim)
  group.add(cruiserMesh)

  const dispose = () => {
    const geos = new Set<THREE.BufferGeometry>()
    const mats = new Set<THREE.Material>()
    group.traverse(obj => {
      const m = obj as THREE.Mesh
      if (m.geometry) geos.add(m.geometry)
      if (Array.isArray(m.material)) m.material.forEach(mat => mats.add(mat))
      else if (m.material) mats.add(m.material)
    })
    geos.forEach(g => g.dispose())
    mats.forEach(m => m.dispose())
  }

  return { group, venues, colliders, cruiserMesh, dispose }
}

export function nearestVenue(
  position: { x: number; z: number },
  venues: readonly DistrictVenue[],
  maxDistance = 5.0,
): { venue: DistrictVenue; distance: number } | null {
  let best: { venue: DistrictVenue; distance: number } | null = null
  for (const venue of venues) {
    const d = Math.hypot(venue.position.x - position.x, venue.position.z - position.z)
    if (d <= maxDistance && (!best || d < best.distance)) best = { venue, distance: d }
  }
  return best
}

export function auraStarsCount(params: {
  homeHarmonyAvg: number
  equippedCount: number
  globalLevel: number
}): number {
  let stars = 1
  if (params.homeHarmonyAvg >= 30) stars += 1
  if (params.homeHarmonyAvg >= 60) stars += 1
  if (params.equippedCount >= 1) stars += 1
  if (params.globalLevel >= 3) stars += 1
  return Math.min(5, Math.max(1, stars))
}
