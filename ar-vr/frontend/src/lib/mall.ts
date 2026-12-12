import * as THREE from 'three'
import type { WallCollider } from './collision'
import type { DistrictVenue } from './district'
import { BRAND } from './brand'
import { MALL_PRODUCTS } from './mallCatalog'

/**
 * Orvyne Galleria: a walkable three-storey shopping mall with a glazed atrium, escalators, a fountain and shops
 * on every floor.
 *
 * Honest scope:
 *  - The geometry is procedural and deterministic. Floors are real walkable surfaces (see `groundHeightAt`).
 *  - Escalators are walkable ramps with animated steps; they carry nobody, you walk them in either direction.
 *  - Six shops are wired to ORVYNE stations: TryOn Fitting Rooms (fitting-room), VELARIS Boutique and Gem & Stone
 *    (display case), Atrium Gallery and Rhythm & Reed (workbench). No public WYA storefront exists; WYA stays in-home.
 *  - Twelve further shops are goods shops: walk to the door and press E to browse stock, fill a cart and check out
 *    with Orvyne credits (see `mallCatalog.ts`). Credits are in-world only; no real payment exists.
 *  - Every shop owns exactly one of the 18 slots (3 floors x 2 sides x 3 rows). `MALL_STORES` is checked for
 *    slot collisions in tests, because two shops built into one slot overlap and one is unreachable.
 */

export const MALL_FLOOR_HEIGHT = 4.6
export const MALL_FLOORS = 3
export const MALL_WIDTH = 44
export const MALL_DEPTH = 30
const WALL = 0.3
const ATRIUM = { x0: -6, x1: 6, z0: -6, z1: 6 }
const ENTRANCE_HALF = 4.5
const STORE_INNER = 12.5
const STEP_UP = 0.65
const RAMP_A = { x0: 7.2, x1: 10.8, zLow: -12, zHigh: -2, yLow: 0, yHigh: MALL_FLOOR_HEIGHT }
const RAMP_B = { x0: -10.8, x1: -7.2, zLow: 12, zHigh: 2, yLow: MALL_FLOOR_HEIGHT, yHigh: MALL_FLOOR_HEIGHT * 2 }

export type MallStoreKind = 'station' | 'shop'
export interface MallStore {
  id: string
  label: string
  floor: 0 | 1 | 2
  side: 'west' | 'east'
  row: 0 | 1 | 2
  kind: MallStoreKind
  station: DistrictVenue['station']
  color: number
  accent: number
  /** Short line on the sign saying what the shop actually does. */
  tagline: string
}

export const MALL_STORES: MallStore[] = [
  { id: 'mall-tryon', label: 'TryOn Fitting Rooms', floor: 0, side: 'east', row: 1, kind: 'station', station: 'fitting-room', color: 0x3a2f24, accent: BRAND.tryon, tagline: 'Fit before you buy' },
  { id: 'mall-denim', label: 'Indigo & Thread', floor: 0, side: 'east', row: 0, kind: 'shop', station: null, color: 0x24324a, accent: 0x60a5fa, tagline: 'Denim & everyday wear' },
  { id: 'mall-sneak', label: 'Stride Footwear', floor: 0, side: 'west', row: 0, kind: 'shop', station: null, color: 0x2a2f3a, accent: 0x34d399, tagline: 'Sneakers & street footwear' },
  { id: 'mall-flora', label: 'Bloom & Vine', floor: 0, side: 'west', row: 1, kind: 'shop', station: null, color: 0x23362c, accent: 0x86efac, tagline: 'Home greenery & decor' },
  { id: 'mall-tech', label: 'Lumen Tech Lounge', floor: 0, side: 'west', row: 2, kind: 'shop', station: null, color: 0x222a3a, accent: 0x38bdf8, tagline: 'Electronics & audio' },
  { id: 'mall-atelier', label: 'The Atelier', floor: 1, side: 'west', row: 1, kind: 'shop', station: null, color: 0x233a33, accent: BRAND.gold, tagline: 'Curated fashion & lifestyle' },
  { id: 'mall-couture', label: 'Maison Couture', floor: 1, side: 'west', row: 0, kind: 'shop', station: null, color: 0x33262f, accent: 0xfb7185, tagline: 'Fashion & occasion wear' },
  { id: 'mall-bags', label: 'Atelier Leather', floor: 1, side: 'east', row: 0, kind: 'shop', station: null, color: 0x3a2d22, accent: 0xf59e0b, tagline: 'Bags & accessories' },
  { id: 'mall-eyes', label: 'Clarity Eyewear', floor: 1, side: 'east', row: 1, kind: 'shop', station: null, color: 0x262a3b, accent: 0xa5b4fc, tagline: 'Eyewear & accessories' },
  { id: 'mall-velaris', label: 'VELARIS Boutique', floor: 2, side: 'east', row: 1, kind: 'station', station: 'display case', color: 0x2e2840, accent: BRAND.velaris, tagline: 'Jewellery design & preview' },
  { id: 'mall-home', label: 'Hearth & Home', floor: 2, side: 'west', row: 0, kind: 'shop', station: null, color: 0x2f2b26, accent: 0xfcd34d, tagline: 'Furniture & home decor' },
  { id: 'mall-books', label: 'Folio Books', floor: 2, side: 'west', row: 1, kind: 'shop', station: null, color: 0x2a2a32, accent: 0x93c5fd, tagline: 'Books & design reads' },
  { id: 'mall-games', label: 'Arcade Orbit', floor: 2, side: 'west', row: 2, kind: 'shop', station: null, color: 0x2a2540, accent: 0xc084fc, tagline: 'Games & collectibles' },
  { id: 'mall-gifts', label: 'Keepsake Gifts', floor: 2, side: 'east', row: 0, kind: 'shop', station: null, color: 0x352a2a, accent: 0xfda4af, tagline: 'Gifts & keepsakes' },
  { id: 'mall-spa', label: 'Serene Spa', floor: 2, side: 'east', row: 2, kind: 'shop', station: null, color: 0x243538, accent: 0x5eead4, tagline: 'Beauty & wellness' },
  { id: 'mall-jewels', label: 'Gem & Stone', floor: 1, side: 'east', row: 2, kind: 'shop', station: null, color: 0x3a2d2a, accent: 0xa5d6a7, tagline: 'Jewellery & accessories' },
  { id: 'mall-atrium', label: 'Atrium Gallery', floor: 1, side: 'west', row: 2, kind: 'station', station: 'workbench', color: 0x273538, accent: 0x6fd3b1, tagline: 'Crafting & exhibits' },
  { id: 'mall-music', label: 'Rhythm & Reed', floor: 0, side: 'east', row: 2, kind: 'station', station: 'workbench', color: 0x252a3d, accent: 0xf6e05e, tagline: 'Music & sound' },
]

export interface MallShopfront {
  id: string
  label: string
  accent: number
  /** World-space door position. */
  position: { x: number; z: number }
  /** World-space walkable room bounds, so callers can tell inside from the concourse. */
  bounds: { minX: number; maxX: number; minZ: number; maxZ: number }
  /** Floor height of the shop. */
  y: number
  floor: number
}

export interface MallProductDisplay {
  productId: string
  storeId: string
  position: { x: number; y: number; z: number }
  rotationY: number
}

export interface MallFrame { elapsed: number; daylight: number }
export interface Mall {
  group: THREE.Group
  /** Plan-space centre. */
  centre: { x: number; z: number }
  /** Walkable perimeter used for "is the player inside the Galleria" checks. */
  footprint: { minX: number; maxX: number; minZ: number; maxZ: number }
  colliders: WallCollider[]
  /** Station shops as district-style venues, positioned on their own floor. */
  venues: Array<DistrictVenue & { y: number; floor: number }>
  /** Goods shops (stock, cart, checkout). Kept apart from `venues` so navigation and NPC routing are unaffected. */
  shopfronts: MallShopfront[]
  /** Physical display objects for products; each carries userData.mallProductId/storeId. */
  productObjects: THREE.Object3D[]
  stores: MallStore[]
  /** Surface height for a mover standing at (x, z) with feet at currentY. */
  groundHeight(x: number, z: number, currentY: number): number
  /** True when the plan position is inside the building footprint. */
  contains(x: number, z: number): boolean
  /** Floor index (0..2) nearest to a feet height. */
  floorAt(y: number): number
  update(frame: MallFrame): void
  dispose(): void
}

const inRect = (x: number, z: number, x0: number, x1: number, z0: number, z1: number) => x >= x0 && x <= x1 && z >= z0 && z <= z1
const lerpRamp = (r: typeof RAMP_A, z: number) => {
  const t = (z - r.zLow) / (r.zHigh - r.zLow)
  return r.yLow + (r.yHigh - r.yLow) * Math.max(0, Math.min(1, t))
}

/** Pure surface model in mall-local coordinates (origin at the centre). Exported for tests. */
export function mallSurfaceHeight(lx: number, lz: number, currentY: number): number {
  const hw = MALL_WIDTH / 2, hd = MALL_DEPTH / 2
  if (!inRect(lx, lz, -hw, hw, -hd, hd)) return 0
  let best = 0
  const reach = currentY + STEP_UP
  const inAtrium = inRect(lx, lz, ATRIUM.x0, ATRIUM.x1, ATRIUM.z0, ATRIUM.z1)
  const inCutA = inRect(lx, lz, RAMP_A.x0 - 0.1, RAMP_A.x1 + 0.1, RAMP_A.zLow - 0.2, RAMP_A.zHigh)
  const inCutB = inRect(lx, lz, RAMP_B.x0 - 0.1, RAMP_B.x1 + 0.1, RAMP_B.zHigh, RAMP_B.zLow + 0.2)
  const consider = (h: number) => { if (h <= reach && h > best) best = h }
  if (!inAtrium && !inCutA) consider(MALL_FLOOR_HEIGHT)
  if (!inAtrium && !inCutB) consider(MALL_FLOOR_HEIGHT * 2)
  if (inRect(lx, lz, RAMP_A.x0, RAMP_A.x1, RAMP_A.zLow, RAMP_A.zHigh)) consider(lerpRamp(RAMP_A, lz))
  if (inRect(lx, lz, RAMP_B.x0, RAMP_B.x1, RAMP_B.zHigh, RAMP_B.zLow)) consider(lerpRamp(RAMP_B, lz))
  return best
}

const seg = (ax: number, az: number, bx: number, bz: number, r = WALL, gate?: { yMin?: number; yMax?: number }): WallCollider =>
  ({ ax, az, bx, bz, r, ...gate })

function storeRect(side: 'west' | 'east', row: number) {
  const z0 = -15 + row * 10, z1 = z0 + 10
  return side === 'east'
    ? { x0: STORE_INNER, x1: MALL_WIDTH / 2, z0, z1 }
    : { x0: -MALL_WIDTH / 2, x1: -STORE_INNER, z0, z1 }
}

/** Plan-space colliders in mall-local coordinates. Exported so tests can verify openings without a renderer. */
export function mallLocalColliders(): WallCollider[] {
  const hw = MALL_WIDTH / 2, hd = MALL_DEPTH / 2
  const c: WallCollider[] = []
  // Shell. The front wall leaves the entrance open.
  c.push(seg(-hw, -hd, -ENTRANCE_HALF, -hd), seg(ENTRANCE_HALF, -hd, hw, -hd))
  c.push(seg(-hw, hd, hw, hd), seg(-hw, -hd, -hw, hd), seg(hw, -hd, hw, hd))
  // Shop dividers and storefronts (identical on every floor). Each shop has a 3.2 m door.
  for (const side of ['west', 'east'] as const) {
    const sx = side === 'east' ? 1 : -1
    for (let row = 0; row < 3; row++) {
      const r = storeRect(side, row)
      const midZ = (r.z0 + r.z1) / 2
      const x = sx * STORE_INNER
      c.push(seg(x, r.z0, x, midZ - 1.6, 0.12), seg(x, midZ + 1.6, x, r.z1, 0.12))
    }
    for (const z of [-5, 5]) c.push(seg(sx * STORE_INNER, z, sx * hw, z, 0.12))
  }
  // Atrium railings, only active on the upper floors so the ground-floor atrium stays open.
  const rail = (yMin: number, yMax: number) => [
    seg(ATRIUM.x0, ATRIUM.z0, ATRIUM.x1, ATRIUM.z0, 0.1, { yMin, yMax }),
    seg(ATRIUM.x0, ATRIUM.z1, ATRIUM.x1, ATRIUM.z1, 0.1, { yMin, yMax }),
    seg(ATRIUM.x0, ATRIUM.z0, ATRIUM.x0, ATRIUM.z1, 0.1, { yMin, yMax }),
    seg(ATRIUM.x1, ATRIUM.z0, ATRIUM.x1, ATRIUM.z1, 0.1, { yMin, yMax }),
  ]
  c.push(...rail(MALL_FLOOR_HEIGHT - 0.5, MALL_FLOOR_HEIGHT * 2 - 0.5), ...rail(MALL_FLOOR_HEIGHT * 2 - 0.5, MALL_FLOOR_HEIGHT * 3))
  // Ground-floor fountain.
  c.push(seg(0, 0, 0, 0, 1.9, { yMax: 1.6 }))
  // Escalator bodies: side skirts are solid so nobody walks off the ramp or under it.
  c.push(seg(RAMP_A.x0 - 0.15, RAMP_A.zLow, RAMP_A.x0 - 0.15, RAMP_A.zHigh, 0.12, { yMax: MALL_FLOOR_HEIGHT * 2 - 0.7 }))
  c.push(seg(RAMP_A.x1 + 0.15, RAMP_A.zLow, RAMP_A.x1 + 0.15, RAMP_A.zHigh, 0.12, { yMax: MALL_FLOOR_HEIGHT * 2 - 0.7 }))
  c.push(seg(RAMP_A.x0, RAMP_A.zHigh - 0.1, RAMP_A.x1, RAMP_A.zHigh - 0.1, 0.12, { yMax: 2.2 }))
  c.push(seg(RAMP_B.x0 - 0.15, RAMP_B.zHigh, RAMP_B.x0 - 0.15, RAMP_B.zLow, 0.12))
  c.push(seg(RAMP_B.x1 + 0.15, RAMP_B.zHigh, RAMP_B.x1 + 0.15, RAMP_B.zLow, 0.12))
  c.push(seg(RAMP_B.x0, RAMP_B.zHigh + 0.1, RAMP_B.x1, RAMP_B.zHigh + 0.1, 0.12, { yMax: MALL_FLOOR_HEIGHT * 2 - 0.7 }))
  c.push(seg(RAMP_B.x0, RAMP_B.zLow + 0.1, RAMP_B.x1, RAMP_B.zLow + 0.1, 0.12, { yMax: MALL_FLOOR_HEIGHT - 0.5 }))
  return c
}

function signTexture(text: string, sub: string, accent: number, bg: number): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 128
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const hex = (n: number) => `#${n.toString(16).padStart(6, '0')}`
  ctx.fillStyle = hex(bg)
  ctx.fillRect(0, 0, 512, 128)
  ctx.fillStyle = hex(accent)
  ctx.fillRect(0, 118, 512, 10)
  ctx.fillStyle = '#f8fafc'
  ctx.font = '600 44px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, 256, 52, 480)
  ctx.fillStyle = hex(accent)
  ctx.font = '500 24px system-ui, sans-serif'
  ctx.fillText(sub, 256, 92, 480)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

export function createMall(plan: { x: number; z: number; w: number; d: number; frontZ: number }): Mall {
  const hw = MALL_WIDTH / 2, hd = MALL_DEPTH / 2
  // Entrance faces -z (toward the district). Sit the building just behind the block's front sidewalk.
  const cx = plan.x
  const cz = Math.min(plan.z, plan.frontZ + 3.5 + hd)
  const group = new THREE.Group()
  group.name = 'orvyne-galleria'
  group.position.set(cx, 0, cz)

  const textures: THREE.Texture[] = []
  const materials: THREE.Material[] = []
  const geometries: THREE.BufferGeometry[] = []
  const mat = <T extends THREE.Material>(m: T) => { materials.push(m); return m }
  const box = (w: number, h: number, d: number, m: THREE.Material, x: number, y: number, z: number, parent: THREE.Object3D = group, shadow = true) => {
    const g = new THREE.BoxGeometry(w, h, d)
    geometries.push(g)
    const mesh = new THREE.Mesh(g, m)
    mesh.position.set(x, y, z)
    mesh.castShadow = shadow
    mesh.receiveShadow = true
    parent.add(mesh)
    return mesh
  }

  const wallMat = mat(new THREE.MeshStandardMaterial({ color: 0xe8e4de, roughness: 0.75 }))
  const darkMat = mat(new THREE.MeshStandardMaterial({ color: 0x1f2430, roughness: 0.6, metalness: 0.3 }))
  const floorMat = mat(new THREE.MeshStandardMaterial({ color: 0xd9d4cc, roughness: 0.22, metalness: 0.08 }))
  const slabMat = mat(new THREE.MeshStandardMaterial({ color: 0xcfcac2, roughness: 0.4 }))
  const glassMat = mat(new THREE.MeshPhysicalMaterial({ color: 0xbfe3ff, transparent: true, opacity: 0.22, roughness: 0.05, metalness: 0.1, side: THREE.DoubleSide, depthWrite: false }))
  const metalMat = mat(new THREE.MeshStandardMaterial({ color: 0xb8bec9, roughness: 0.3, metalness: 0.85 }))
  const lightMat = mat(new THREE.MeshStandardMaterial({ color: 0xfff4d6, emissive: 0xffe9b0, emissiveIntensity: 0.9 }))
  const waterMat = mat(new THREE.MeshStandardMaterial({ color: 0x4aa3d8, roughness: 0.1, metalness: 0.3, transparent: true, opacity: 0.85 }))
  const plantMat = mat(new THREE.MeshStandardMaterial({ color: 0x2f7d4f, roughness: 0.9 }))
  const potMat = mat(new THREE.MeshStandardMaterial({ color: 0x6b5b4b, roughness: 0.8 }))
  const benchMat = mat(new THREE.MeshStandardMaterial({ color: 0x8a6a4a, roughness: 0.7 }))

  const FH = MALL_FLOOR_HEIGHT
  const totalH = FH * MALL_FLOORS

  // Floors. Ground is a polished slab; upper floors are slabs with the atrium and escalator openings cut out.
  box(MALL_WIDTH, 0.12, MALL_DEPTH, floorMat, 0, 0.02, 0, group, false)
  const slabPieces = (yTop: number, cut: { x0: number; x1: number; z0: number; z1: number }) => {
    // Footprint minus the atrium hole and one escalator cut-out, as rectangles.
    const rects: Array<[number, number, number, number]> = []
    const xs = [-hw, ATRIUM.x0, ATRIUM.x1, hw]
    // Front band, rear band, then left/right of the atrium, then split around the escalator cut-out.
    rects.push([-hw, hw, -hd, ATRIUM.z0], [-hw, hw, ATRIUM.z1, hd], [xs[0], ATRIUM.x0, ATRIUM.z0, ATRIUM.z1], [ATRIUM.x1, xs[3], ATRIUM.z0, ATRIUM.z1])
    const out: Array<[number, number, number, number]> = []
    for (const r of rects) {
      const [x0, x1, z0, z1] = r
      const ix0 = Math.max(x0, cut.x0), ix1 = Math.min(x1, cut.x1), iz0 = Math.max(z0, cut.z0), iz1 = Math.min(z1, cut.z1)
      if (ix0 >= ix1 || iz0 >= iz1) { out.push(r); continue }
      if (x0 < ix0) out.push([x0, ix0, z0, z1])
      if (ix1 < x1) out.push([ix1, x1, z0, z1])
      if (z0 < iz0) out.push([ix0, ix1, z0, iz0])
      if (iz1 < z1) out.push([ix0, ix1, iz1, z1])
    }
    for (const [x0, x1, z0, z1] of out) box(x1 - x0, 0.3, z1 - z0, slabMat, (x0 + x1) / 2, yTop - 0.15, (z0 + z1) / 2)
  }
  slabPieces(FH, { x0: RAMP_A.x0 - 0.1, x1: RAMP_A.x1 + 0.1, z0: RAMP_A.zLow - 0.2, z1: RAMP_A.zHigh })
  slabPieces(FH * 2, { x0: RAMP_B.x0 - 0.1, x1: RAMP_B.x1 + 0.1, z0: RAMP_B.zHigh, z1: RAMP_B.zLow + 0.2 })

  // Shell: solid side/back walls, glazed front with an open entrance, glazed roof over the atrium.
  box(WALL, totalH, MALL_DEPTH, wallMat, -hw, totalH / 2, 0)
  box(WALL, totalH, MALL_DEPTH, wallMat, hw, totalH / 2, 0)
  box(MALL_WIDTH, totalH, WALL, wallMat, 0, totalH / 2, hd)
  const frontSide = hw - ENTRANCE_HALF
  for (const s of [-1, 1]) {
    const x = s * (ENTRANCE_HALF + frontSide / 2)
    box(frontSide, totalH, 0.12, glassMat, x, totalH / 2, -hd, group, false)
    for (let k = 0; k <= 6; k++) box(0.1, totalH, 0.2, metalMat, s * (ENTRANCE_HALF + (frontSide * k) / 6), totalH / 2, -hd, group, false)
  }
  box(ENTRANCE_HALF * 2 + 1.2, 1.4, 0.5, darkMat, 0, 3.6, -hd - 0.1)
  {
    const hole = 7.2
    box(MALL_WIDTH, 0.4, hd - hole, wallMat, 0, totalH + 0.2, -(hd + hole) / 2)
    box(MALL_WIDTH, 0.4, hd - hole, wallMat, 0, totalH + 0.2, (hd + hole) / 2)
    box(hw - hole, 0.4, hole * 2, wallMat, -(hw + hole) / 2, totalH + 0.2, 0)
    box(hw - hole, 0.4, hole * 2, wallMat, (hw + hole) / 2, totalH + 0.2, 0)
  }
  // Skylight bays over the atrium: the roof deck has a hole, glass sits in it.
  box(14.4, 0.12, 14.4, glassMat, 0, totalH + 0.42, 0, group, false)
  for (let k = -3; k <= 3; k++) {
    box(0.12, 0.2, 14.4, metalMat, k * 2.4, totalH + 0.55, 0, group, false)
    box(14.4, 0.2, 0.12, metalMat, 0, totalH + 0.55, k * 2.4, group, false)
  }

  // Atrium railings and ceiling light strips, each floor.
  for (let f = 1; f < MALL_FLOORS; f++) {
    const y = FH * f
    for (const s of [-1, 1]) {
      box(12.2, 1.0, 0.06, glassMat, 0, y + 0.5, s * 6, group, false)
      box(0.06, 1.0, 12.2, glassMat, s * 6, y + 0.5, 0, group, false)
      box(12.2, 0.06, 0.1, metalMat, 0, y + 1.0, s * 6, group, false)
      box(0.1, 0.06, 12.2, metalMat, s * 6, y + 1.0, 0, group, false)
    }
  }
  for (let f = 0; f < MALL_FLOORS; f++) {
    for (let k = -2; k <= 2; k++) {
      box(0.25, 0.05, 6, lightMat, k * 3.6 + (k === 0 ? 0 : 0), FH * (f + 1) - 0.1, 9.5, group, false)
    }
  }

  // Fountain.
  const basin = new THREE.Mesh(new THREE.CylinderGeometry(1.9, 2.0, 0.7, 28), mat(new THREE.MeshStandardMaterial({ color: 0xe9e5df, roughness: 0.4 })))
  basin.position.set(0, 0.35, 0)
  basin.castShadow = true
  group.add(basin)
  geometries.push(basin.geometry)
  const pool = new THREE.Mesh(new THREE.CircleGeometry(1.7, 28), waterMat)
  pool.rotation.x = -Math.PI / 2
  pool.position.set(0, 0.62, 0)
  group.add(pool)
  geometries.push(pool.geometry)
  const jet = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.12, 1.6, 10), waterMat)
  jet.position.set(0, 1.4, 0)
  group.add(jet)
  geometries.push(jet.geometry)

  // Escalators: sloped body plus animated steps.
  const rampLen = (r: typeof RAMP_A) => Math.hypot(r.zHigh - r.zLow, r.yHigh - r.yLow)
  const steps: Array<{ mesh: THREE.Mesh; r: typeof RAMP_A; offset: number }> = []
  const stepGeo = new THREE.BoxGeometry(3.0, 0.1, 0.4)
  geometries.push(stepGeo)
  const stepMat = mat(new THREE.MeshStandardMaterial({ color: 0x3b4252, roughness: 0.5, metalness: 0.5 }))
  const buildRamp = (r: typeof RAMP_A) => {
    const len = rampLen(r)
    const angle = Math.atan2(r.yHigh - r.yLow, Math.abs(r.zHigh - r.zLow))
    const dirZ = Math.sign(r.zHigh - r.zLow)
    const cxr = (r.x0 + r.x1) / 2, czr = (r.zLow + r.zHigh) / 2, cyr = (r.yLow + r.yHigh) / 2
    const body = box(3.2, 0.5, len, darkMat, cxr, cyr - 0.35, czr)
    body.rotation.x = -angle * dirZ
    for (const s of [-1, 1]) {
      const rail = box(0.12, 0.9, len, glassMat, cxr + s * 1.7, cyr + 0.45, czr, group, false)
      rail.rotation.x = -angle * dirZ
    }
    const n = Math.round(len / 0.4)
    for (let i = 0; i < n; i++) {
      const m = new THREE.Mesh(stepGeo, stepMat)
      m.castShadow = false
      group.add(m)
      steps.push({ mesh: m, r, offset: i / n })
    }
  }
  buildRamp(RAMP_A)
  buildRamp(RAMP_B)
  const placeSteps = (elapsed: number) => {
    for (const s of steps) {
      const t = (((s.offset + elapsed * 0.08) % 1) + 1) % 1
      s.mesh.position.set((s.r.x0 + s.r.x1) / 2, s.r.yLow + (s.r.yHigh - s.r.yLow) * t + 0.02, s.r.zLow + (s.r.zHigh - s.r.zLow) * t)
      s.mesh.rotation.x = 0
    }
  }
  placeSteps(0)

  // Shops: glazed storefront with a sign, floor light and a simple display fixture inside.
  const venues: Mall['venues'] = []
  const shopfronts: MallShopfront[] = []
  const productObjects: THREE.Object3D[] = []
  const manMat = mat(new THREE.MeshStandardMaterial({ color: 0xdcd6cf, roughness: 0.6 }))
  const addStore = (st: MallStore) => {
    const r = storeRect(st.side, st.row)
    const y0 = FH * st.floor
    const sx = st.side === 'east' ? 1 : -1
    const midZ = (r.z0 + r.z1) / 2
    const tint = mat(new THREE.MeshStandardMaterial({ color: st.color, roughness: 0.7 }))
    box(r.x1 - r.x0 - 0.4, 0.04, r.z1 - r.z0 - 0.2, tint, (r.x0 + r.x1) / 2, y0 + 0.09, midZ, group, false)
    const accent = mat(new THREE.MeshStandardMaterial({ color: st.accent, emissive: st.accent, emissiveIntensity: st.kind === 'station' ? 0.9 : 0.55 }))
    const fx = sx * STORE_INNER
    // Glass either side of the 3.2 m door and a header above it.
    box(0.08, 3.4, 4.4, glassMat, fx, y0 + 1.9, midZ - 3.4, group, false)
    box(0.08, 3.4, 4.4, glassMat, fx, y0 + 1.9, midZ + 3.4, group, false)
    box(0.14, 0.6, 3.2, darkMat, fx, y0 + 3.8, midZ)
    const tex = signTexture(st.label, st.tagline, st.accent, st.color)
    if (tex) textures.push(tex)
    const signMat = mat(new THREE.MeshBasicMaterial(tex ? { map: tex } : { color: st.accent }))
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(4.2, 1.05), signMat)
    geometries.push(sign.geometry)
    sign.position.set(fx - sx * 0.1, y0 + 4.0, midZ)
    sign.rotation.y = -sx * Math.PI / 2
    group.add(sign)
    box(0.06, 0.08, 6.4, accent, fx - sx * 0.04, y0 + 3.55, midZ, group, false)
    // Display fixtures: two plinths with mannequin-like figures and a back-wall shelf.
    for (const dz of [-2.4, 2.4]) {
      box(0.9, 0.2, 0.9, darkMat, sx * 16, y0 + 0.2, midZ + dz)
      const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.2, 1.0, 4, 10), manMat)
      body.position.set(sx * 16, y0 + 1.05, midZ + dz)
      body.castShadow = true
      group.add(body)
      geometries.push(body.geometry)
      const head = new THREE.Mesh(new THREE.SphereGeometry(0.13, 12, 10), manMat)
      head.position.set(sx * 16, y0 + 1.95, midZ + dz)
      group.add(head)
      geometries.push(head.geometry)
    }
    box(0.4, 2.2, r.z1 - r.z0 - 1.2, tint, sx * (hw - 0.4), y0 + 1.2, midZ)
    box(0.42, 0.08, r.z1 - r.z0 - 1.2, accent, sx * (hw - 0.4), y0 + 2.4, midZ, group, false)
    const halo = new THREE.Mesh(new THREE.RingGeometry(0.9, 1.15, 32), mat(new THREE.MeshBasicMaterial({ color: st.accent, transparent: true, opacity: st.kind === 'station' ? 0.75 : 0.35, side: THREE.DoubleSide })))
    halo.rotation.x = -Math.PI / 2
    halo.position.set(fx + sx * -1.4, y0 + 0.13, midZ)
    group.add(halo)
    geometries.push(halo.geometry)

    // Physical product displays for goods shops. Click opens the exact product in the shop UI.
    if (st.kind === 'shop') {
      const products = MALL_PRODUCTS.filter(p => p.storeId === st.id).slice(0, 4)
      products.forEach((product, index) => {
        const dz = [-3.2, -1.1, 1.1, 3.2][index] ?? (-3.2 + index * 2.1)
        const baseX = sx * 17.8
        const baseZ = midZ + dz
        const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.5, 0.18, 16), darkMat)
        stand.position.set(baseX, y0 + 0.18, baseZ)
        stand.castShadow = true
        stand.receiveShadow = true
        stand.userData.mallProductId = product.id
        stand.userData.mallStoreId = st.id
        group.add(stand)
        geometries.push(stand.geometry)
        productObjects.push(stand)

        const color = (product.colors?.[0] || '#9ca3af') as string
        const card = new THREE.Mesh(new THREE.BoxGeometry(0.72, 0.72, 0.08), mat(new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.15, emissive: st.accent, emissiveIntensity: 0.08 })))
        card.position.set(baseX, y0 + 0.72, baseZ)
        card.rotation.y = -sx * Math.PI / 2
        card.castShadow = true
        card.userData.mallProductId = product.id
        card.userData.mallStoreId = st.id
        group.add(card)
        geometries.push(card.geometry)
        productObjects.push(card)

        const tag = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 0.24), mat(new THREE.MeshBasicMaterial({ color: st.accent, transparent: true, opacity: 0.82, side: THREE.DoubleSide })))
        tag.position.set(baseX - sx * 0.06, y0 + 1.2, baseZ)
        tag.rotation.y = -sx * Math.PI / 2
        tag.userData.mallProductId = product.id
        tag.userData.mallStoreId = st.id
        group.add(tag)
        geometries.push(tag.geometry)
        productObjects.push(tag)
      })
    }

    if (st.kind === 'station') {
      // Venue position is expressed in world coordinates for nearestVenue.
      venues.push({
        id: st.id as DistrictVenue['id'], label: st.label, station: st.station,
        position: { x: cx + sx * 14.2, z: cz + midZ }, color: st.color, accent: st.accent,
        y: y0, floor: st.floor,
      })
    }
    // Every storefront is interactable: station shops open workspaces, goods shops open the product catalogue.
    shopfronts.push({
      id: st.id, label: st.label, accent: st.accent,
      position: { x: cx + sx * 14.2, z: cz + midZ },
      bounds: { minX: cx + r.x0, maxX: cx + r.x1, minZ: cz + r.z0, maxZ: cz + r.z1 },
      y: y0, floor: st.floor,
    })
  }
  MALL_STORES.forEach(addStore)

  // Add a few physical sample displays for goods shops so clicking a product opens the real shop.
  const makeProductCard = (storeId: string, productId: string, x: number, y: number, z: number, color: number) => {
    const geo = new THREE.BoxGeometry(0.7, 0.7, 0.08)
    const m = new THREE.MeshStandardMaterial({ color, roughness: 0.45, metalness: 0.15 })
    const mesh = new THREE.Mesh(geo, m)
    mesh.position.set(x, y, z)
    mesh.castShadow = true
    mesh.receiveShadow = true
    mesh.userData.mallProductId = productId
    mesh.userData.mallStoreId = storeId
    group.add(mesh)
    geometries.push(geo); materials.push(m)
    productObjects.push(mesh)
  }
  for (const st of MALL_STORES.filter(s => s.kind === 'shop')) {
    const midZ = -MALL_DEPTH / 2 + 15 + st.row * 10 + 5
    const sx = st.side === 'east' ? 1 : -1
    const y0 = st.floor * FH
    const items = MALL_PRODUCTS.filter(p => p.storeId === st.id).slice(0, 3)
    items.forEach((p, i) => makeProductCard(st.id, p.id, cx + sx * 13.2, y0 + 1.1, cz + midZ - 1.2 + i * 1.2, st.accent))
  }


  // Concourse dressing: benches, planters and a directory board near the entrance on each floor.
  for (let f = 0; f < MALL_FLOORS; f++) {
    const y0 = FH * f
    for (const x of [-3.2, 3.2]) {
      box(1.8, 0.08, 0.5, benchMat, x, y0 + 0.5, 9.6)
      box(1.8, 0.4, 0.1, darkMat, x, y0 + 0.25, 9.6)
    }
    for (const x of [-9, 9]) {
      if (f > 0 && Math.abs(x) > 8) continue
      box(0.9, 0.5, 0.9, potMat, x, y0 + 0.3, 12.8)
      const bush = new THREE.Mesh(new THREE.SphereGeometry(0.62, 14, 10), plantMat)
      bush.position.set(x, y0 + 1.0, 12.8)
      bush.castShadow = true
      group.add(bush)
      geometries.push(bush.geometry)
    }
  }
  const dirTex = signTexture('Orvyne Galleria', 'G TryOn & shops · L1 fashion & craft · L2 VELARIS & home', BRAND.gold, 0x11131a)
  if (dirTex) textures.push(dirTex)
  const dir = new THREE.Mesh(new THREE.PlaneGeometry(4, 1), mat(new THREE.MeshBasicMaterial(dirTex ? { map: dirTex } : { color: 0x1f2430 })))
  geometries.push(dir.geometry)
  dir.position.set(0, 3.2, hd - 0.25)
  dir.rotation.y = Math.PI
  group.add(dir)

  // Interior light pools, kept few: one per floor in the atrium.
  const pools: THREE.PointLight[] = []
  for (let f = 0; f < MALL_FLOORS; f++) {
    const l = new THREE.PointLight(0xfff0d8, 0.0, 26, 1.6)
    l.position.set(0, FH * f + 3.4, 0)
    group.add(l)
    pools.push(l)
  }

  const colliders = mallLocalColliders().map(c => ({ ...c, ax: c.ax + cx, az: c.az + cz, bx: c.bx + cx, bz: c.bz + cz }))
  const footprint = { minX: cx - hw, maxX: cx + hw, minZ: cz - hd, maxZ: cz + hd }
  return {
    group,
    centre: { x: cx, z: cz },
    footprint,
    colliders,
    venues,
    shopfronts,
    productObjects,
    stores: MALL_STORES,
    groundHeight: (x, z, y) => mallSurfaceHeight(x - cx, z - cz, y),
    contains: (x, z) => inRect(x, z, footprint.minX, footprint.maxX, footprint.minZ, footprint.maxZ),
    floorAt: y => Math.max(0, Math.min(MALL_FLOORS - 1, Math.round(y / FH))),
    update({ elapsed, daylight }) {
      placeSteps(elapsed)
      jet.scale.y = 1 + Math.sin(elapsed * 2.4) * 0.08
      // Interior stays lit; it just glows a touch harder after dark.
      for (const l of pools) l.intensity = 0.35 + (1 - daylight) * 0.9
      lightMat.emissiveIntensity = 0.7 + (1 - daylight) * 0.6
    },
    dispose() {
      geometries.forEach(g => g.dispose())
      materials.forEach(m => m.dispose())
      textures.forEach(t => t.dispose())
    },
  }
}

/** Nearest goods shop door on the player's own floor, or null. Mirrors `nearestVenue`. */
export function nearestShopfront(
  position: { x: number; z: number; y?: number },
  shopfronts: readonly MallShopfront[],
  maxDistance = 5.0,
): { shop: MallShopfront; distance: number } | null {
  let best: { shop: MallShopfront; distance: number } | null = null
  for (const shop of shopfronts) {
    if (position.y !== undefined && Math.abs(position.y - shop.y) > 2.4) continue
    const d = Math.hypot(shop.position.x - position.x, shop.position.z - position.z)
    if (d <= maxDistance && (!best || d < best.distance)) best = { shop, distance: d }
  }
  return best
}

/** True when a standing player is inside that shop's room on its own floor. */
export function storeContains(
  shop: Pick<MallShopfront, 'bounds' | 'y'>,
  position: { x: number; z: number; y?: number },
): boolean {
  if (position.y !== undefined && Math.abs(position.y - shop.y) > 2.4) return false
  return position.x >= shop.bounds.minX && position.x <= shop.bounds.maxX
    && position.z >= shop.bounds.minZ && position.z <= shop.bounds.maxZ
}

/** Slot key used to detect two shops placed in the same spot. */
export const storeSlotKey = (s: Pick<MallStore, 'floor' | 'side' | 'row'>) => `${s.floor}:${s.side}:${s.row}`
