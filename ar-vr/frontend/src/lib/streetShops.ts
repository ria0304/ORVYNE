import * as THREE from 'three'
import type { DistrictVenue } from './district'
import type { WallCollider } from './collision'
import type { Frontage } from './fashionStreet'

/** Walk-in pop-up boutiques built on the pavement in front of a street-facing building. */

export const SHOP_DEPTH = 3.8
export const SHOP_HEIGHT = 3.5
const DOOR_W = 2.4
const MIN_GAP = SHOP_DEPTH + 0.3
const WALL_T = 0.16

export function isShopFront(f: Frontage): boolean {
  return f.gap >= MIN_GAP && f.width >= 7
}

export interface StreetShop {
  group: THREE.Group
  colliders: WallCollider[]
  venue: DistrictVenue
  dispose(): void
}

const RACK_COLORS = [0xe11d48, 0x111827, 0xf5f5f4, 0x2563eb, 0xf59e0b, 0x7c3aed, 0x10b981, 0x92400e]

/**
 * Local frame: origin on the building face centre, +z points out into the street, +x runs along the face.
 * The door is centred in the street-facing wall.
 */
export function buildStreetShop(f: Frontage, index: number, brand: string, neon: number, rng: () => number, station: DistrictVenue['station']): StreetShop {
  const width = Math.min(f.width - 1, 9)
  const group = new THREE.Group()
  group.name = `street-shop-${index}`
  group.position.set(f.x, 0, f.z)
  group.rotation.y = f.yaw
  const sin = Math.sin(f.yaw), cos = Math.cos(f.yaw)
  // Rotation about Y by yaw maps local (x, z) to world (x cos + z sin, -x sin + z cos).
  const world = (lx: number, lz: number) => ({ x: f.x + lx * cos + lz * sin, z: f.z - lx * sin + lz * cos })

  const disposables: Array<{ dispose(): void }> = []
  const wallMat = new THREE.MeshStandardMaterial({ color: 0x15171d, roughness: 0.6, metalness: 0.3 })
  const floorMat = new THREE.MeshStandardMaterial({ color: 0xcfc7bb, roughness: 0.35, metalness: 0.05 })
  const glowMat = new THREE.MeshStandardMaterial({ color: 0xfff0d6, emissive: 0xffe2b0, emissiveIntensity: 1.3, roughness: 0.4 })
  const woodMat = new THREE.MeshStandardMaterial({ color: 0x7a5a3a, roughness: 0.6 })
  const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x9fb4c8, roughness: 0.04, transparent: true, opacity: 0.22, metalness: 0.1 })
  const neonMat = new THREE.MeshStandardMaterial({ color: neon, emissive: neon, emissiveIntensity: 1.6 })
  disposables.push(wallMat, floorMat, glowMat, woodMat, glassMat, neonMat)

  const box = (w: number, h: number, d: number, mat: THREE.Material, x: number, y: number, z: number) => {
    const g = new THREE.BoxGeometry(w, h, d)
    disposables.push(g)
    const m = new THREE.Mesh(g, mat)
    m.position.set(x, y, z)
    m.castShadow = true
    m.receiveShadow = true
    group.add(m)
    return m
  }

  const half = width / 2
  box(width, 0.06, SHOP_DEPTH, floorMat, 0, 0.04, SHOP_DEPTH / 2)
  box(width + 0.3, 0.14, SHOP_DEPTH + 0.3, wallMat, 0, SHOP_HEIGHT + 0.07, SHOP_DEPTH / 2) // roof
  box(width - 0.6, 0.05, 0.4, glowMat, 0, SHOP_HEIGHT - 0.04, SHOP_DEPTH / 2) // ceiling light strip
  box(WALL_T, SHOP_HEIGHT, SHOP_DEPTH, wallMat, -half, SHOP_HEIGHT / 2, SHOP_DEPTH / 2)
  box(WALL_T, SHOP_HEIGHT, SHOP_DEPTH, wallMat, half, SHOP_HEIGHT / 2, SHOP_DEPTH / 2)
  const seg = half - DOOR_W / 2
  box(seg, SHOP_HEIGHT, WALL_T, wallMat, -(half - seg / 2), SHOP_HEIGHT / 2, SHOP_DEPTH)
  box(seg, SHOP_HEIGHT, WALL_T, wallMat, half - seg / 2, SHOP_HEIGHT / 2, SHOP_DEPTH)
  box(DOOR_W, SHOP_HEIGHT - 2.5, WALL_T, wallMat, 0, 2.5 + (SHOP_HEIGHT - 2.5) / 2, SHOP_DEPTH) // lintel
  box(seg - 0.3, 1.9, 0.03, glassMat, -(half - seg / 2), 1.65, SHOP_DEPTH + 0.02) // display glass
  box(seg - 0.3, 1.9, 0.03, glassMat, half - seg / 2, 1.65, SHOP_DEPTH + 0.02)
  box(width, 0.12, 0.1, neonMat, 0, SHOP_HEIGHT - 0.2, SHOP_DEPTH + 0.1) // neon trim over the door

  // Interior: clothing rails along both side walls, a counter and a shelf of folded stock on the back wall.
  const railCount = Math.max(2, Math.floor((SHOP_DEPTH - 1) / 0.9))
  for (const side of [-1, 1]) {
    box(0.04, 0.04, SHOP_DEPTH - 1.2, woodMat, side * (half - 0.55), 1.55, SHOP_DEPTH / 2 - 0.3)
    for (let r = 0; r < railCount * 2; r++) {
      const gm = new THREE.MeshStandardMaterial({ color: RACK_COLORS[Math.floor(rng() * RACK_COLORS.length)], roughness: 0.8 })
      disposables.push(gm)
      box(0.06, 0.9, 0.28, gm, side * (half - 0.55), 1.05, 0.35 + (r % railCount) * 0.8 + (r >= railCount ? 0.35 : 0))
    }
  }
  box(Math.min(2.4, width * 0.35), 1.0, 0.6, woodMat, 0, 0.55, 1.2) // counter
  for (let s = 0; s < 3; s++) for (let k = 0; k < 4; k++) {
    const gm = new THREE.MeshStandardMaterial({ color: RACK_COLORS[(s * 3 + k) % RACK_COLORS.length], roughness: 0.85 })
    disposables.push(gm)
    box(0.7, 0.2, 0.4, gm, -1.5 + k * 1.0, 0.7 + s * 0.6, 0.35)
  }

  const interior = world(0, SHOP_DEPTH * 0.55)
  const door = world(0, SHOP_DEPTH)
  const colliders: WallCollider[] = []
  const wall = (ax: number, az: number, bx: number, bz: number) => {
    const a = world(ax, az), b = world(bx, bz)
    colliders.push({ ax: a.x, az: a.z, bx: b.x, bz: b.z, r: WALL_T / 2 + 0.05 })
  }
  wall(-half, 0, -half, SHOP_DEPTH)
  wall(half, 0, half, SHOP_DEPTH)
  wall(-half, SHOP_DEPTH, -DOOR_W / 2, SHOP_DEPTH)
  wall(DOOR_W / 2, SHOP_DEPTH, half, SHOP_DEPTH)
  wall(-half, 0, half, 0)

  const venue: DistrictVenue = {
    id: `street-shop-${index}` as DistrictVenue['id'],
    label: `${brand} Street Shop`,
    station,
    position: { x: interior.x, z: interior.z },
    color: 0x15171d,
    accent: neon,
    // The walkable room is wider and deeper than the street pavilions. Bounds
    // are local to the shop so the doorway stays outside while the room does not.
    interiorBounds: { halfWidth: Math.max(1, half - 0.4), halfDepth: SHOP_DEPTH * 0.45 },
    rotation: f.yaw,
  }
  void door
  return {
    group, colliders, venue,
    dispose() { disposables.forEach(d => d.dispose()) },
  }
}
