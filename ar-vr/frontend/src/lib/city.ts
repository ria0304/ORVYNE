import * as THREE from 'three'
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js'
import type { WallCollider } from './collision'
import { applySurface } from './surfaces'
import { createFashionStreet } from './fashionStreet'
import type { DistrictVenue } from './district'
import type { Season, Weather } from './environment'
import { createWalkerState, stepWalkerBehaviour, walkerVisible, wrapAngle, type WalkerBehaviourState, type WalkerMood } from './ambientBehaviour'

/**
 * ORVYNE city: a procedural urban surround built outside the district bounds.
 *
 * Honest scope:
 *  - Buildings, roads, sidewalks, lamps, trees, crossings and the park are static, deterministic scenery with
 *    collision capsules for buildings. Buildings are not enterable.
 *  - Ambient cars drive fixed lanes and keep headway/yield to the player; they are not simulated drivers.
 *  - Ambient pedestrians walk fixed sidewalk loops. They are background crowd, NOT the scheduled, persistent
 *    inhabitants from npcs.ts.
 *  - Traffic lights cycle visually; they do not govern the ambient cars.
 */

export const CITY_PITCH = 48
export const CITY_ROAD_W = 10
export const CITY_SIDEWALK = 3
export const CITY_RINGS = 3
const LOT_CELL = 16
const ALLEY = 1.6

export type CityLotKind = 'landmark' | 'tower' | 'midrise' | 'lowrise'
export interface CityLot {
  id: string
  cx: number
  cz: number
  w: number
  d: number
  h: number
  tint: number
  kind: CityLotKind
  tier?: { w: number; d: number; h: number }
}
export interface CityBlock { id: string; x0: number; x1: number; z0: number; z1: number; kind: 'built' | 'park' | 'landmark' | 'mall' }
export interface CityMarking { x: number; z: number; yaw: number }
export interface CityCrossing { x: number; z: number; yaw: number }
export interface CityPoint { x: number; z: number }
export interface CityLoop { id: string; points: CityPoint[]; cumulative: number[]; length: number }
export interface CityPlan {
  limit: number
  inner: number
  extent: number
  lines: number[]
  blocks: CityBlock[]
  lots: CityLot[]
  dashes: CityMarking[]
  crossings: CityCrossing[]
  lamps: CityPoint[]
  trees: Array<CityPoint & { s: number }>
  intersections: CityPoint[]
  carLoops: Array<{ loop: CityLoop; cars: number; speed: number }>
  walkLoops: Array<{ loop: CityLoop; walkers: number }>
  landmark: { x: number; z: number; h: number }
  /** Centre and open lot of the reserved shopping-mall block, directly south of the district. */
  mall: { x: number; z: number; w: number; d: number; frontZ: number }
}

function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Closed rounded-rectangle path in plan space, sampled densely. Starts at (half, -(half-r)) heading +z. */
export function roundedRectLoop(id: string, half: number, radius: number, reverse = false): CityLoop {
  const r = Math.min(radius, half - 0.5)
  const k = half - r
  const pts: CityPoint[] = []
  const straight = (ax: number, az: number, bx: number, bz: number) => {
    const len = Math.hypot(bx - ax, bz - az)
    const n = Math.max(1, Math.ceil(len / 2))
    for (let i = 0; i < n; i++) pts.push({ x: ax + ((bx - ax) * i) / n, z: az + ((bz - az) * i) / n })
  }
  const arc = (cx: number, cz: number, a0: number) => {
    const n = Math.max(4, Math.ceil((r * Math.PI) / 2 / 0.6))
    for (let i = 0; i < n; i++) {
      const a = a0 + ((Math.PI / 2) * i) / n
      pts.push({ x: cx + r * Math.cos(a), z: cz + r * Math.sin(a) })
    }
  }
  straight(half, -k, half, k)
  arc(k, k, 0)
  straight(k, half, -k, half)
  arc(-k, k, Math.PI / 2)
  straight(-half, k, -half, -k)
  arc(-k, -k, Math.PI)
  straight(-k, -half, k, -half)
  arc(k, -k, Math.PI * 1.5)
  if (reverse) pts.reverse()
  const cumulative = [0]
  for (let i = 1; i <= pts.length; i++) {
    const a = pts[i - 1], b = pts[i % pts.length]
    cumulative.push(cumulative[i - 1] + Math.hypot(b.x - a.x, b.z - a.z))
  }
  return { id, points: pts, cumulative, length: cumulative[pts.length] }
}

/** Position and heading (yaw about +y, 0 = facing +z) at arc length `s` along a closed loop. */
export function sampleLoop(loop: CityLoop, s: number): { x: number; z: number; yaw: number } {
  const L = loop.length
  const t = ((s % L) + L) % L
  let lo = 0, hi = loop.points.length
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (loop.cumulative[mid] <= t) lo = mid
    else hi = mid
  }
  const a = loop.points[lo], b = loop.points[(lo + 1) % loop.points.length]
  const seg = loop.cumulative[lo + 1] - loop.cumulative[lo] || 1
  const f = (t - loop.cumulative[lo]) / seg
  return { x: a.x + (b.x - a.x) * f, z: a.z + (b.z - a.z) * f, yaw: Math.atan2(b.x - a.x, b.z - a.z) }
}

export function planCity(limit: number, seed = 20260101): CityPlan {
  const rng = mulberry32(seed)
  const inner = limit + 6
  const lines: number[] = []
  for (let k = CITY_RINGS; k >= 0; k--) lines.push(-(inner + k * CITY_PITCH))
  for (let k = 0; k <= CITY_RINGS; k++) lines.push(inner + k * CITY_PITCH)
  const extent = inner + CITY_RINGS * CITY_PITCH
  const half = CITY_ROAD_W / 2
  const innerIndex = CITY_RINGS // block interval index spanning the district
  const parkIndex = { i: innerIndex + 1, j: innerIndex + 1 }
  const landmarkIndex = { i: innerIndex, j: 0 }
  const mallIndex = { i: innerIndex, j: innerIndex + 1 }
  let mall: CityPlan['mall'] = { x: 0, z: 0, w: 0, d: 0, frontZ: 0 }

  const blocks: CityBlock[] = []
  const lots: CityLot[] = []
  let landmark = { x: 0, z: 0, h: 0 }

  for (let i = 0; i < lines.length - 1; i++) {
    for (let j = 0; j < lines.length - 1; j++) {
      if (i === innerIndex && j === innerIndex) continue
      const x0 = lines[i] + half, x1 = lines[i + 1] - half
      const z0 = lines[j] + half, z1 = lines[j + 1] - half
      const isPark = i === parkIndex.i && j === parkIndex.j
      const isLandmark = i === landmarkIndex.i && j === landmarkIndex.j
      const isMall = i === mallIndex.i && j === mallIndex.j
      const id = `block-${i}-${j}`
      blocks.push({ id, x0, x1, z0, z1, kind: isPark ? 'park' : isLandmark ? 'landmark' : isMall ? 'mall' : 'built' })
      if (isPark) continue
      if (isMall) {
        // The mall block is reserved: no generic lots. The Galleria brings its own geometry and colliders.
        mall = { x: (x0 + x1) / 2, z: (z0 + z1) / 2, w: x1 - x0, d: z1 - z0, frontZ: z0 }
        continue
      }
      if (isLandmark) {
        const cx = (x0 + x1) / 2, cz = (z0 + z1) / 2
        const h = 96
        landmark = { x: cx, z: cz, h }
        lots.push({ id: `${id}-tower`, cx, cz, w: 18, d: 18, h, tint: 0x9fb4d6, kind: 'landmark', tier: { w: 11, d: 11, h: 26 } })
        continue
      }
      const ux0 = x0 + CITY_SIDEWALK, ux1 = x1 - CITY_SIDEWALK
      const uz0 = z0 + CITY_SIDEWALK, uz1 = z1 - CITY_SIDEWALK
      const nx = Math.max(1, Math.round((ux1 - ux0) / LOT_CELL))
      const nz = Math.max(1, Math.round((uz1 - uz0) / LOT_CELL))
      const cw = (ux1 - ux0) / nx, cd = (uz1 - uz0) / nz
      for (let a = 0; a < nx; a++) {
        for (let b = 0; b < nz; b++) {
          const cx = ux0 + cw * (a + 0.5), cz = uz0 + cd * (b + 0.5)
          const downtown = Math.exp(-Math.hypot(cx, cz) / 120)
          const roll = rng()
          let h: number, kind: CityLotKind
          if (roll < 0.25 + downtown * 0.5) { h = 38 + rng() * 34 * (0.5 + downtown); kind = 'tower' }
          else if (roll < 0.7) { h = 16 + rng() * 18; kind = 'midrise' }
          else { h = 7 + rng() * 8; kind = 'lowrise' }
          const w = Math.max(6, cw - ALLEY - rng() * 2)
          const d = Math.max(6, cd - ALLEY - rng() * 2)
          const tint = [0xd9dee8, 0xc9d3e3, 0xe2d8cc, 0xb9c4d4, 0xd8cfc4, 0xaab8cc][Math.floor(rng() * 6)]
          lots.push({
            id: `${id}-${a}-${b}`, cx, cz, w, d, h, tint, kind,
            tier: h > 30 ? { w: w * 0.62, d: d * 0.62, h: h * 0.22 } : undefined,
          })
        }
      }
    }
  }

  // Road centre-line dashes, skipped inside intersections.
  const dashes: CityMarking[] = []
  const nearLine = (t: number) => lines.some(l => Math.abs(t - l) < half + 2.4)
  for (const c of lines) {
    for (let t = -extent; t <= extent; t += 8) {
      if (nearLine(t)) continue
      dashes.push({ x: c, z: t, yaw: 0 })
      dashes.push({ x: t, z: c, yaw: Math.PI / 2 })
    }
  }

  // Zebra crossings on all four arms of every intersection.
  const intersections: CityPoint[] = []
  const crossings: CityCrossing[] = []
  for (const x of lines) {
    for (const z of lines) {
      intersections.push({ x, z })
      const off = half + 1.9
      crossings.push({ x, z: z + off, yaw: 0 }, { x, z: z - off, yaw: 0 })
      crossings.push({ x: x + off, z, yaw: Math.PI / 2 }, { x: x - off, z, yaw: Math.PI / 2 })
    }
  }

  // Street furniture along each built block's sidewalk.
  const lamps: CityPoint[] = []
  const trees: Array<CityPoint & { s: number }> = []
  const perimeter = (b: CityBlock, inset: number, spacing: number, phase: number, push: (p: CityPoint) => void) => {
    const xa = b.x0 + inset, xb = b.x1 - inset, za = b.z0 + inset, zb = b.z1 - inset
    const edge = (ax: number, az: number, bx: number, bz: number) => {
      const len = Math.hypot(bx - ax, bz - az)
      for (let t = phase * spacing + spacing / 2; t < len - 4; t += spacing) {
        if (t < 4) continue
        push({ x: ax + ((bx - ax) * t) / len, z: az + ((bz - az) * t) / len })
      }
    }
    edge(xa, za, xb, za); edge(xb, za, xb, zb); edge(xb, zb, xa, zb); edge(xa, zb, xa, za)
  }
  for (const b of blocks) {
    if (b.kind === 'park') {
      const cx = (b.x0 + b.x1) / 2, cz = (b.z0 + b.z1) / 2
      for (let n = 0; n < 34; n++) {
        const ang = rng() * Math.PI * 2
        const rad = 8 + rng() * ((b.x1 - b.x0) / 2 - 12)
        trees.push({ x: cx + Math.cos(ang) * rad, z: cz + Math.sin(ang) * rad, s: 0.9 + rng() * 0.8 })
      }
    }
    perimeter(b, CITY_SIDEWALK - 0.6, 18, 0, p => lamps.push(p))
    perimeter(b, 1.2, 22, 0.5, p => trees.push({ ...p, s: 0.7 + rng() * 0.4 }))
  }

  // Ambient traffic: two-way ring roads at the district and one block out. Lane geometry stays inside the intersections.
  const carLoops: CityPlan['carLoops'] = []
  const walkLoops: CityPlan['walkLoops'] = []
  const ringLine = (k: number) => inner + k * CITY_PITCH
  for (const k of [0, 1]) {
    const line = ringLine(k)
    carLoops.push(
      { loop: roundedRectLoop(`cars-${k}-out`, line + 2.5, half + 2.5, false), cars: k === 0 ? 4 : 7, speed: k === 0 ? 7 : 9 },
      { loop: roundedRectLoop(`cars-${k}-in`, line - 2.5, half - 2.5, true), cars: k === 0 ? 3 : 6, speed: k === 0 ? 6.5 : 8.5 },
    )
  }
  walkLoops.push(
    { loop: roundedRectLoop('walk-0', inner + 6.2, 3, false), walkers: 8 },
    { loop: roundedRectLoop('walk-1', inner + CITY_PITCH - 6.2, 3, true), walkers: 9 },
  )

  return { limit, inner, extent, lines, blocks, lots, dashes, crossings, lamps, trees, intersections, carLoops, walkLoops, landmark, mall }
}

/** Building footprints as single capsule colliders so the player cannot walk through facades. */
export function cityColliders(plan: CityPlan): WallCollider[] {
  return plan.lots.map(lot => {
    const long = Math.max(lot.w, lot.d), short = Math.min(lot.w, lot.d)
    const r = short / 2
    const span = (long - short) / 2
    return lot.w >= lot.d
      ? { ax: lot.cx - span, az: lot.cz, bx: lot.cx + span, bz: lot.cz, r }
      : { ax: lot.cx, az: lot.cz - span, bx: lot.cx, bz: lot.cz + span, r }
  })
}

export const daylightAt = (timeOfDay: number) => Math.min(1, Math.max(0, Math.sin((timeOfDay - 0.25) * Math.PI * 2) * 1.5))

const SEASON_CANOPY: Record<Season, number> = { spring: 0x4ade80, summer: 0x2d6a4f, autumn: 0xd97706, winter: 0x94a3b8 }

export const SIGN_HEIGHT = 0.8
export const SIGN_WIDTH = 0.6
export const SIGN_DEPTH = 0.02

const TREE_SPECIES = [
  { canopyColor: 0x4ade80, trunkColor: 0x5c4033, name: 'oak' },
  { canopyColor: 0x2d6a4f, trunkColor: 0x5c4033, name: 'maple' },
  { canopyColor: 0xd99a6c, trunkColor: 0x5c4033, name: 'ginkgo' },
  { canopyColor: 0x94a3b8, trunkColor: 0x5c4033, name: 'pine' },
]

export const SIGN_HEIGHT = 0.8
export const SIGN_WIDTH = 0.6
export const SIGN_DEPTH = 0.02

function facadeTextures(seed: number): { map: THREE.CanvasTexture; emissive: THREE.CanvasTexture } | null {
  if (typeof document === 'undefined') return null
  const rng = mulberry32(seed)
  const cell = 32, n = 8, size = cell * n
  const base = document.createElement('canvas'), glow = document.createElement('canvas')
  base.width = base.height = glow.width = glow.height = size
  const b = base.getContext('2d'), g = glow.getContext('2d')
  if (!b || !g) return null
  b.fillStyle = '#d6dbe4'; b.fillRect(0, 0, size, size)
  g.fillStyle = '#000'; g.fillRect(0, 0, size, size)
  const warm = ['#ffd9a0', '#ffe9c2', '#ffcf8a', '#bfe3ff']
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      const x = c * cell, y = r * cell
      const lit = rng() < 0.42
      const grad = b.createLinearGradient(0, y + 5, 0, y + cell - 5)
      grad.addColorStop(0, lit ? '#4a4636' : '#2b3a52'); grad.addColorStop(1, lit ? '#2f2c22' : '#141c2b')
      b.fillStyle = grad; b.fillRect(x + 6, y + 5, cell - 12, cell - 10)
      b.fillStyle = '#aab3c2'; b.fillRect(x, y + cell - 2, cell, 2)
      if (lit) { g.fillStyle = warm[Math.floor(rng() * warm.length)]; g.fillRect(x + 6, y + 5, cell - 12, cell - 10) }
    }
  }
  const make = (canvas: HTMLCanvasElement, srgb: boolean) => {
    const tex = new THREE.CanvasTexture(canvas)
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping
    tex.anisotropy = 4
    if (srgb) tex.colorSpace = THREE.SRGBColorSpace
    return tex
  }
  return { map: make(base, true), emissive: make(glow, true) }
}

const WIN_W = 3.2 * 8, WIN_H = 3.6 * 8

function boxFacade(lot: { cx: number; cz: number; w: number; d: number; h: number; y?: number }, color: THREE.Color, rng: () => number) {
  const g = new THREE.BoxGeometry(lot.w, lot.h, lot.d)
  g.translate(lot.cx, (lot.y ?? 0) + lot.h / 2, lot.cz)
  const uv = g.getAttribute('uv') as THREE.BufferAttribute
  const faceWidth = [lot.d, lot.d, 0, 0, lot.w, lot.w]
  for (let f = 0; f < 6; f++) {
    const off = rng()
    for (let v = 0; v < 4; v++) {
      const i = f * 4 + v
      if (f === 2 || f === 3) uv.setXY(i, 0.012, 0.012)
      else uv.setXY(i, uv.getX(i) * (faceWidth[f] / WIN_W) + off, uv.getY(i) * (lot.h / WIN_H))
    }
  }
  const col = new Float32Array(g.getAttribute('position').count * 3)
  for (let i = 0; i < col.length / 3; i++) {
    const face = Math.floor(i / 4)
    const k = face === 2 ? 0.62 : 1
    col[i * 3] = color.r * k; col[i * 3 + 1] = color.g * k; col[i * 3 + 2] = color.b * k
  }
  g.setAttribute('color', new THREE.BufferAttribute(col, 3))
  return g
}

export interface CityUpdate {
  timeOfDay: number
  weather: Weather
  season: Season
  dt: number
  elapsed: number
  player?: { x: number; z: number }
  npcs?: Array<{ x: number; z: number }>
}
export interface CityStats { buildings: number; cars: number; pedestrians: number; lamps: number; trees: number; crossings: number }
export interface City {
  group: THREE.Group
  plan: CityPlan
  colliders: WallCollider[]
  /** Walk-in street boutiques (wardrobe / fitting-room stations). */
  venues: DistrictVenue[]
  /** One capsule per ambient car, mutated in place every update so spread copies stay current. */
  carColliders: WallCollider[]
  stats: CityStats
  /** Read-only view of ambient pedestrians for tests and HUD hints. */
  inspectWalkers(): WalkerSnapshot[]
  update(frame: CityUpdate): void
  dispose(): void
}

interface Car { mesh: THREE.Group; loopIndex: number; s: number; speed: number; length: number; collider: WallCollider; blockedFor: number }
interface Walker {
  mesh: THREE.Group; legs: [THREE.Object3D, THREE.Object3D]; arms: [THREE.Object3D, THREE.Object3D]; head: THREE.Object3D
  loop: CityLoop; s: number; speed: number; phase: number; gait: number; index: number; state: WalkerBehaviourState
}
export interface WalkerSnapshot { mood: WalkerMood; x: number; z: number; visible: boolean; speedScale: number }


const STREET_SNEAKERS = [0xf5f5f4, 0xef4444, 0x22d3ee, 0xfacc15, 0x111827, 0xa3e635]
const STREET_ACCENTS = [0xff2d95, 0x22d3ee, 0xfacc15, 0xa3e635, 0xf97316]
const STREET_BOTTOMS = [0x111827, 0xf5f5f4, 0x4b5320, 0x1e3a8a, 0x7c6a58, 0x0f0f0f]
const STREET_TOPS = [0x111827, 0xf5f5f4, 0x6b7280, 0x7f1d1d, 0x1e3a5f, 0x365314, 0xe7d3b5, 0xc026d3]
const streetGeo = {
  hood: new THREE.SphereGeometry(0.2, 10, 8),
  capTop: new THREE.CylinderGeometry(0.18, 0.19, 0.09, 12),
  capBrim: new THREE.BoxGeometry(0.2, 0.02, 0.14),
  bag: new THREE.BoxGeometry(0.28, 0.32, 0.14),
  strap: new THREE.BoxGeometry(0.04, 0.7, 0.04),
  shoe: new THREE.BoxGeometry(0.16, 0.1, 0.26),
  stripe: new THREE.BoxGeometry(0.15, 0.04, 0.17),
}

/**
 * Gives each ambient pedestrian a streetwear look: hoodie or cropped jacket, caps, sneakers in loud colours, cargo or
 * wide-leg tones, crossbody bags and contrast stripes. Everything shares geometry so the extra cost is small.
 */
function dressStreetwear(
  mesh: THREE.Group, head: THREE.Object3D, legL: THREE.Object3D, legR: THREE.Object3D,
  top: THREE.MeshStandardMaterial, bottom: THREE.MeshStandardMaterial, _salt: number, rng: () => number,
) {
  top.color.setHex(STREET_TOPS[Math.floor(rng() * STREET_TOPS.length)])
  bottom.color.setHex(STREET_BOTTOMS[Math.floor(rng() * STREET_BOTTOMS.length)])
  const accent = new THREE.MeshStandardMaterial({ color: STREET_ACCENTS[Math.floor(rng() * STREET_ACCENTS.length)], roughness: 0.6 })
  const sneaker = new THREE.MeshStandardMaterial({ color: STREET_SNEAKERS[Math.floor(rng() * STREET_SNEAKERS.length)], roughness: 0.5 })
  for (const leg of [legL, legR]) {
    const shoe = new THREE.Mesh(streetGeo.shoe, sneaker)
    shoe.position.set(0, -0.78, 0.04)
    leg.add(shoe)
  }
  const style = rng()
  if (style < 0.4) {
    // Hoodie with the hood bunched at the neck.
    const hood = new THREE.Mesh(streetGeo.hood, top)
    hood.position.set(0, 1.42, -0.06); hood.scale.set(1.1, 0.7, 0.9)
    mesh.add(hood)
  } else if (style < 0.75) {
    // Cap.
    const cap = new THREE.Mesh(streetGeo.capTop, accent); cap.position.set(0, 0.14, 0)
    const brim = new THREE.Mesh(streetGeo.capBrim, accent); brim.position.set(0, 0.11, 0.17)
    head.add(cap, brim)
  } else {
    // Contrast jacket stripe across the chest.
    const stripe = new THREE.Mesh(streetGeo.stripe, accent)
    stripe.position.set(0, 1.28, 0.1)
    stripe.scale.set(2.2, 1, 1)
    mesh.add(stripe)
  }
  if (rng() < 0.55) {
    const bag = new THREE.Mesh(streetGeo.bag, rng() < 0.5 ? accent : bottom)
    bag.position.set(0.2, 0.92, 0.12)
    const strap = new THREE.Mesh(streetGeo.strap, bottom)
    strap.position.set(0, 1.12, 0.12); strap.rotation.z = 0.5
    mesh.add(bag, strap)
  }
}

export function createCity(limit: number, seed = 20260101): City {
  const plan = planCity(limit, seed)
  const rng = mulberry32(seed ^ 0x9e3779b9)
  const group = new THREE.Group()
  group.name = 'orvyne-city'
  const half = CITY_ROAD_W / 2
  const tmp = new THREE.Object3D()

  // Roads
  const roadMat = applySurface(new THREE.MeshStandardMaterial({ color: 0x2a2f38, roughness: 0.88 }), 'asphalt')
  const roadGeo = new THREE.BoxGeometry(1, 0.02, 1)
  const roads = new THREE.InstancedMesh(roadGeo, roadMat, plan.lines.length * 2)
  let ri = 0
  const span = plan.extent + half
  for (const c of plan.lines) {
    tmp.position.set(c, -0.01, 0); tmp.rotation.set(0, 0, 0); tmp.scale.set(CITY_ROAD_W, 1, span * 2); tmp.updateMatrix(); roads.setMatrixAt(ri++, tmp.matrix)
    tmp.position.set(0, -0.01, c); tmp.scale.set(span * 2, 1, CITY_ROAD_W); tmp.updateMatrix(); roads.setMatrixAt(ri++, tmp.matrix)
  }
  roads.receiveShadow = true
  group.add(roads)

  // Sidewalk slabs and park lawn
  const walkMat = applySurface(new THREE.MeshStandardMaterial({ color: 0x8b93a1, roughness: 0.86, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }), 'concrete')
  const lawnMat = applySurface(new THREE.MeshStandardMaterial({ color: 0x3f7d3a, roughness: 0.95, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }), 'grass')
  const slabGeo = new THREE.BoxGeometry(1, 0.03, 1)
  const builtBlocks = plan.blocks.filter(b => b.kind !== 'park')
  const parkBlocks = plan.blocks.filter(b => b.kind === 'park')
  const slabs = new THREE.InstancedMesh(slabGeo, walkMat, builtBlocks.length)
  builtBlocks.forEach((b, i) => {
    tmp.position.set((b.x0 + b.x1) / 2, 0, (b.z0 + b.z1) / 2); tmp.scale.set(b.x1 - b.x0, 1, b.z1 - b.z0); tmp.rotation.set(0, 0, 0); tmp.updateMatrix(); slabs.setMatrixAt(i, tmp.matrix)
  })
  slabs.receiveShadow = true
  group.add(slabs)
  const lawns = new THREE.InstancedMesh(slabGeo, lawnMat, Math.max(1, parkBlocks.length))
  parkBlocks.forEach((b, i) => {
    tmp.position.set((b.x0 + b.x1) / 2, 0, (b.z0 + b.z1) / 2); tmp.scale.set(b.x1 - b.x0, 1, b.z1 - b.z0); tmp.rotation.set(0, 0, 0); tmp.updateMatrix(); lawns.setMatrixAt(i, tmp.matrix)
  })
  lawns.count = parkBlocks.length
  group.add(lawns)

  // Park pond and plaza ring
  for (const b of parkBlocks) {
    const cx = (b.x0 + b.x1) / 2, cz = (b.z0 + b.z1) / 2
    const pond = new THREE.Mesh(new THREE.CircleGeometry(7, 40), new THREE.MeshStandardMaterial({ color: 0x2b6a8f, roughness: 0.15, metalness: 0.4, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }))
    pond.rotation.x = -Math.PI / 2; pond.position.set(cx, 0.02, cz); group.add(pond)
    const ring = new THREE.Mesh(new THREE.RingGeometry(7.2, 9.2, 40), new THREE.MeshStandardMaterial({ color: 0x8b93a3, roughness: 0.8, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }))
    ring.rotation.x = -Math.PI / 2; ring.position.set(cx, 0.021, cz); group.add(ring)
  }

  // Lane dashes and zebra crossings
  const markMat = new THREE.MeshStandardMaterial({ color: 0xe5e7eb, roughness: 0.7, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 })
  const dashGeo = new THREE.BoxGeometry(0.22, 0.012, 3.2)
  const dashes = new THREE.InstancedMesh(dashGeo, markMat, plan.dashes.length)
  plan.dashes.forEach((m, i) => { tmp.position.set(m.x, 0.006, m.z); tmp.rotation.set(0, m.yaw, 0); tmp.scale.set(1, 1, 1); tmp.updateMatrix(); dashes.setMatrixAt(i, tmp.matrix) })
  group.add(dashes)
  const BARS = 8
  const barGeo = new THREE.BoxGeometry(0.7, 0.012, 3)
  const bars = new THREE.InstancedMesh(barGeo, markMat, plan.crossings.length * BARS)
  plan.crossings.forEach((c, i) => {
    for (let k = 0; k < BARS; k++) {
      const lateral = (k - (BARS - 1) / 2) * ((CITY_ROAD_W - 1.4) / (BARS - 1))
      tmp.position.set(c.x + (c.yaw === 0 ? lateral : 0), 0.006, c.z + (c.yaw === 0 ? 0 : lateral))
      tmp.rotation.set(0, c.yaw, 0); tmp.scale.set(1, 1, 1); tmp.updateMatrix(); bars.setMatrixAt(i * BARS + k, tmp.matrix)
    }
  })
  group.add(bars)

// Signs along streets and at crossings
const signMat = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.8 })
const signGeo = new THREE.BoxGeometry(SIGN_WIDTH, SIGN_HEIGHT, SIGN_DEPTH)
const signYawSignals = plan.intersections.filter(p => Math.abs(p.x) <= plan.inner + CITY_PITCH && Math.abs(p.z) <= plan.inner + CITY_PITCH)
const signCount = signYawSignals.length * 4 // 4 signs per intersection
const signs = new THREE.InstancedMesh(signGeo, signMat, signCount)
let si = 0
signYawSignals.forEach((node, n) => {
  for (const offset of [-1, 1]) {
    for (const axis of [0, 1]) {
      const sx = node.x + (axis === 0 ? half + 0.8 : -(half + 0.8)), sz = node.z + (axis === 0 ? -(half + 0.8) : half + 0.8)
      tmp.rotation.set(0, 0, 0); tmp.scale.set(1, 1, 1)
      tmp.position.set(sx, 0.85, sz); tmp.updateMatrix(); signs.setMatrixAt(si, tmp.matrix)
      si++
    }
  }
})
signs.count = si
group.add(signs)

// Vegetation variety improvement - seasonal canopy already handled above

  // Buildings: one merged draw call with a procedural lit-window facade
  const textures = facadeTextures(seed)
  const facadeMat = new THREE.MeshStandardMaterial({
    vertexColors: true, roughness: 0.78, metalness: 0.12,
    map: textures?.map ?? null, emissiveMap: textures?.emissive ?? null,
    emissive: new THREE.Color(0xffffff), emissiveIntensity: 0,
  })
  const parts: THREE.BufferGeometry[] = []
  const color = new THREE.Color()
  for (const lot of plan.lots) {
    color.setHex(lot.tint)
    parts.push(boxFacade(lot, color, rng))
    if (lot.tier) parts.push(boxFacade({ cx: lot.cx, cz: lot.cz, w: lot.tier.w, d: lot.tier.d, h: lot.tier.h, y: lot.h }, color, rng))
  }
  const buildings = new THREE.Mesh(mergeGeometries(parts, false)!, facadeMat)
  buildings.name = 'city-buildings'
  buildings.frustumCulled = false
  group.add(buildings)
  const fashion = createFashionStreet(plan, rng)
  group.add(fashion.group)
  parts.forEach(p => p.dispose())

  // Landmark crown and beacon
  const crownMat = new THREE.MeshStandardMaterial({ color: 0xc084fc, emissive: 0xc084fc, emissiveIntensity: 1.2 })
  const lm = plan.landmark
  const crownY = lm.h + 26
  const crown = new THREE.Mesh(new THREE.TorusGeometry(7, 0.35, 10, 48), crownMat)
  crown.rotation.x = Math.PI / 2; crown.position.set(lm.x, crownY - 2, lm.z); crown.name = 'landmark-crown'
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.4, 16, 8), new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.7, roughness: 0.3 }))
  mast.position.set(lm.x, crownY + 6, lm.z)
  const beaconMat = new THREE.MeshStandardMaterial({ color: 0xff4d6d, emissive: 0xff4d6d, emissiveIntensity: 1.4 })
  const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.7, 12, 12), beaconMat)
  beacon.position.set(lm.x, crownY + 14.4, lm.z)
  group.add(crown, mast, beacon)

  // Lamps and trees (instanced)
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.5, roughness: 0.5 })
  const bulbMat = new THREE.MeshStandardMaterial({ color: 0xfde68a, emissive: 0xf59e0b, emissiveIntensity: 0.1 })
  const poles = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.07, 0.1, 4.6, 6), poleMat, plan.lamps.length)
  const bulbs = new THREE.InstancedMesh(new THREE.SphereGeometry(0.28, 6, 4), bulbMat, plan.lamps.length)
  plan.lamps.forEach((p, i) => {
    tmp.rotation.set(0, 0, 0); tmp.scale.set(1, 1, 1)
    tmp.position.set(p.x, 2.3, p.z); tmp.updateMatrix(); poles.setMatrixAt(i, tmp.matrix)
    tmp.position.set(p.x, 4.7, p.z); tmp.updateMatrix(); bulbs.setMatrixAt(i, tmp.matrix)
  })
  group.add(poles, bulbs)
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.9 })
  const canopyMat = new THREE.MeshStandardMaterial({ color: SEASON_CANOPY.spring, roughness: 0.85, flatShading: true })
  const trunks = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.15, 0.22, 2.2, 6), trunkMat, plan.trees.length)
  const canopies = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1.5, 1), canopyMat, plan.trees.length)
  plan.trees.forEach((t, i) => {
    const speciesIndex = i % TREE_SPECIES.length
    const species = TREE_SPECIES[speciesIndex]
    const scale = t.s * (0.9 + Math.random() * 0.2)
    const colorAdjust = species.canopyColor === SEASON_CANOPY.spring ? 1 : 
                       species.canopyColor === SEASON_CANOPY.summer ? 1.02 :
                       species.canopyColor === SEASON_CANOPY.autumn ? 0.98 : 1.01
    tmp.rotation.set(0, (i * 1.7) % 6.28, 0)
    tmp.scale.set(scale, scale * 1.1, scale)
    tmp.position.set(t.x, 1.1 * scale * colorAdjust, t.z)
    tmp.updateMatrix(); trunks.setMatrixAt(i, tmp.matrix)
    tmp.scale.set(scale, scale * 1.1 * colorAdjust, scale)
    tmp.position.set(t.x, 3.0 * scale, t.z)
    tmp.updateMatrix(); canopies.setMatrixAt(i, tmp.matrix)
    canopyMat.color.setHex(species.canopyColor)
    trunkMat.color.setHex(species.trunkColor)
  })
  // restore default colors
  canopyMat.color.setHex(SEASON_CANOPY.spring)
  trunkMat.color.setHex(0x5c4033)
  group.add(trunks, canopies)

// Benches along park edges
const benchMat = new THREE.MeshStandardMaterial({ color: 0x475569, roughness: 0.7 })
const benchSeatGeo = new THREE.BoxGeometry(1.5, 0.4, 0.4)
const benchLegGeo = new THREE.BoxGeometry(0.15, 0.6, 0.15)
for (const b of parkBlocks) {
  const cx = (b.x0 + b.x1) / 2, cz = (b.z0 + b.z1) / 2
  for (let n = 0; n < 4; n++) {
    const angle = (n * Math.PI / 2) - Math.PI / 4
    const dx = Math.cos(angle) * 6, dz = Math.sin(angle) * 6
    const mesh = new THREE.Group()
    const seat = new THREE.Mesh(benchSeatGeo, benchMat)
    seat.position.set(dx, 0.2, dz)
    const leg1 = new THREE.Mesh(benchLegGeo, benchMat)
    leg1.position.set(dx - 0.45, 0, dz - 0.45)
    const leg2 = new THREE.Mesh(benchLegGeo, benchMat)
    leg2.position.set(dx + 0.45, 0, dz - 0.45)
    const leg3 = new THREE.Mesh(benchLegGeo, benchMat)
    leg3.position.set(dx - 0.45, 0, dz + 0.45)
    const leg4 = new THREE.Mesh(benchLegGeo, benchMat)
    leg4.position.set(dx + 0.45, 0, dz + 0.45)
    mesh.add(seat, leg1, leg2, leg3, leg4)
    mesh.position.set(cx, 0, cz)
    group.add(mesh)
  }
}

// Trash cans at block corners
const trashMat = new THREE.MeshStandardMaterial({ color: 0x333333, roughness: 0.6 })
const trashGeo = new THREE.BoxGeometry(0.3, 0.6, 0.3)
const trashLidGeo = new THREE.BoxGeometry(0.35, 0.05, 0.35)
for (const b of blocks) {
  if (b.kind === 'park') continue
  const cx = (b.x0 + b.x1) / 2, cz = (b.z0 + b.z1) / 2
  for (const corner of [{x: b.x0, z: b.z0}, {x: b.x1, z: b.z0}, {x: b.x0, z: b.z1}, {x: b.x1, z: b.z1}]) {
    const mesh = new THREE.Group()
    const body = new THREE.Mesh(trashGeo, trashMat)
    const lid = new THREE.Mesh(trashLidGeo, trashMat)
    lid.position.y = 0.575
    mesh.add(body, lid)
    mesh.position.set(corner.x + 0.5, 0, corner.z + 0.5)
    group.add(mesh)
  }
}

  // Traffic signals (visual only): two heads per intersection nearest the district
  const signalNodes = plan.intersections.filter(p => Math.abs(p.x) <= plan.inner + CITY_PITCH && Math.abs(p.z) <= plan.inner + CITY_PITCH)
  const lightCols = [0xef4444, 0xfbbf24, 0x22c55e]
  const axisMats = [0, 1].map(() => lightCols.map(c => new THREE.MeshStandardMaterial({ color: c, emissive: c, emissiveIntensity: 0.1 })))
  const headGeo = new THREE.SphereGeometry(0.22, 6, 4)
  const housingGeo = new THREE.BoxGeometry(0.5, 1.5, 0.5)
  const housingMat = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.6 })
  const signalCount = signalNodes.length * 2
  const sigPoles = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.08, 0.1, 4, 6), poleMat, signalCount)
  const sigHousings = new THREE.InstancedMesh(housingGeo, housingMat, signalCount)
  const sigLamps = [0, 1].map(axis => lightCols.map((_, k) => new THREE.InstancedMesh(headGeo, axisMats[axis][k], signalNodes.length)))
  signalNodes.forEach((node, n) => {
    for (const axis of [0, 1]) {
      const sx = node.x + (axis === 0 ? half + 0.8 : -(half + 0.8)), sz = node.z + (axis === 0 ? -(half + 0.8) : half + 0.8)
      tmp.rotation.set(0, 0, 0); tmp.scale.set(1, 1, 1)
      tmp.position.set(sx, 2, sz); tmp.updateMatrix(); sigPoles.setMatrixAt(n * 2 + axis, tmp.matrix)
      tmp.position.set(sx, 4.4, sz); tmp.updateMatrix(); sigHousings.setMatrixAt(n * 2 + axis, tmp.matrix)
      lightCols.forEach((_, k) => {
        tmp.position.set(sx, 4.9 - k * 0.5, sz); tmp.updateMatrix(); sigLamps[axis][k].setMatrixAt(n, tmp.matrix)
      })
    }
  })
  group.add(sigPoles, sigHousings, ...sigLamps.flat())

  // Ambient cars
  const paints = [0xe11d48, 0x2563eb, 0xf59e0b, 0x10b981, 0xe5e7eb, 0x111827, 0x7c3aed].map(c => new THREE.MeshPhysicalMaterial({ color: c, metalness: 0.65, roughness: 0.3, clearcoat: 1, clearcoatRoughness: 0.06, envMapIntensity: 1.2 }))
  const glassMat = new THREE.MeshPhysicalMaterial({ color: 0x0b1220, metalness: 0.3, roughness: 0.05, clearcoat: 1, envMapIntensity: 1.6 })
  const tyreMat = new THREE.MeshStandardMaterial({ color: 0x0f1115, roughness: 0.9 })
  const headMat = new THREE.MeshStandardMaterial({ color: 0xfff7d6, emissive: 0xfff2b0, emissiveIntensity: 0.1 })
  const tailMat = new THREE.MeshStandardMaterial({ color: 0xff3b3b, emissive: 0xff1a1a, emissiveIntensity: 0.1 })
  const bodyGeo = new THREE.BoxGeometry(1.9, 0.62, 4.3)
  const cabinGeo = new THREE.BoxGeometry(1.65, 0.55, 2.2)
  const wheelParts = [[-0.95, 1.35], [0.95, 1.35], [-0.95, -1.35], [0.95, -1.35]].map(([wx, wz]) => {
    const g = new THREE.CylinderGeometry(0.36, 0.36, 0.24, 10); g.rotateZ(Math.PI / 2); g.translate(wx, 0.36, wz); return g
  })
  const wheelsGeo = mergeGeometries(wheelParts, false)!
  wheelParts.forEach(g => g.dispose())
  const lampPair = (z: number) => {
    const parts = [-0.6, 0.6].map(sx => { const g = new THREE.BoxGeometry(0.4, 0.18, 0.08); g.translate(sx, 0.7, z); return g })
    const merged = mergeGeometries(parts, false)!
    parts.forEach(g => g.dispose())
    return merged
  }
  const headsGeo = lampPair(2.17)
  const tailsGeo = lampPair(-2.17)
  const cars: Car[] = []
  const carColliders: WallCollider[] = []
  plan.carLoops.forEach(({ loop, cars: count, speed }, loopIndex) => {
    for (let n = 0; n < count; n++) {
      const mesh = new THREE.Group()
      mesh.name = 'ambient-car'
      const body = new THREE.Mesh(bodyGeo, paints[(loopIndex * 3 + n) % paints.length]); body.position.y = 0.62
      const cabin = new THREE.Mesh(cabinGeo, glassMat); cabin.position.set(0, 1.18, -0.2)
      mesh.add(body, cabin)
      mesh.add(new THREE.Mesh(wheelsGeo, tyreMat), new THREE.Mesh(headsGeo, headMat), new THREE.Mesh(tailsGeo, tailMat))
      group.add(mesh)
      const collider: WallCollider = { ax: 0, az: 0, bx: 0, bz: 0, r: 0.95, kind: 'vehicle' }
      const start = sampleLoop(loop, (loop.length / count) * n)
      collider.ax = start.x - Math.sin(start.yaw) * 1.2; collider.az = start.z - Math.cos(start.yaw) * 1.2
      collider.bx = start.x + Math.sin(start.yaw) * 1.2; collider.bz = start.z + Math.cos(start.yaw) * 1.2
      carColliders.push(collider)
      cars.push({ mesh, loopIndex, s: (loop.length / count) * n, speed, length: 4.3, collider, blockedFor: 0 })
    }
  })

  // Ambient pedestrians
  const skin = [0xf1c27d, 0xe0ac69, 0xc68642, 0x8d5524, 0xffdbac]
  const clothes = [0xc084fc, 0xf472b6, 0x38bdf8, 0xfbbf24, 0x34d399, 0xe5e7eb, 0x64748b, 0xfb7185]
  const torsoGeo = new THREE.CylinderGeometry(0.22, 0.26, 0.7, 8)
  const headGeoP = new THREE.SphereGeometry(0.17, 10, 10)
  const legGeo = new THREE.BoxGeometry(0.14, 0.75, 0.16)
  const armGeo = new THREE.BoxGeometry(0.1, 0.55, 0.1)
  const noseGeo = new THREE.BoxGeometry(0.06, 0.06, 0.08)
  const walkers: Walker[] = []
  plan.walkLoops.forEach(({ loop, walkers: count }) => {
    for (let n = 0; n < count; n++) {
      const mesh = new THREE.Group()
      mesh.name = 'ambient-pedestrian'
      const shirt = new THREE.MeshStandardMaterial({ color: clothes[Math.floor(rng() * clothes.length)], roughness: 0.8 })
      const trousers = new THREE.MeshStandardMaterial({ color: [0x1f2937, 0x334155, 0x3f3f46, 0x1e3a8a][Math.floor(rng() * 4)], roughness: 0.85 })
      const torso = new THREE.Mesh(torsoGeo, shirt); torso.position.y = 1.1
      const skinMat = new THREE.MeshStandardMaterial({ color: skin[Math.floor(rng() * skin.length)], roughness: 0.7 })
      const head = new THREE.Group(); head.position.y = 1.65
      const nose = new THREE.Mesh(noseGeo, skinMat); nose.position.set(0, -0.02, 0.18)
      head.add(new THREE.Mesh(headGeoP, skinMat), nose)
      const armL = new THREE.Group(), armR = new THREE.Group()
      armL.position.set(-0.3, 1.4, 0); armR.position.set(0.3, 1.4, 0)
      const alm = new THREE.Mesh(armGeo, shirt); alm.position.y = -0.27
      const arm2 = new THREE.Mesh(armGeo, shirt); arm2.position.y = -0.27
      armL.add(alm); armR.add(arm2)
      const legL = new THREE.Group(), legR = new THREE.Group()
      legL.position.set(-0.11, 0.75, 0); legR.position.set(0.11, 0.75, 0)
      const lm = new THREE.Mesh(legGeo, trousers); lm.position.y = -0.375
      const rm = new THREE.Mesh(legGeo, trousers); rm.position.y = -0.375
      legL.add(lm); legR.add(rm)
      mesh.add(torso, head, legL, legR, armL, armR)
      dressStreetwear(mesh, head, legL, legR, shirt, trousers, n + mesh.id, rng)
      group.add(mesh)
      walkers.push({
        mesh, legs: [legL, legR], arms: [armL, armR], head, loop, s: (loop.length / count) * n + rng() * 4,
        speed: 1.1 + rng() * 0.5, phase: rng() * 6.28, gait: 0, index: walkers.length, state: createWalkerState(),
      })
    }
  })


  const update = (f: CityUpdate) => {
    const daylight = daylightAt(f.timeOfDay)
    fashion.update(daylight, f.elapsed)
    const night = 1 - daylight
    const dusk = f.weather === 'rain' ? Math.max(night, 0.55) : night
    facadeMat.emissiveIntensity = 0.15 + dusk * 0.95
    bulbMat.emissiveIntensity = 0.1 + dusk * 1.6
    headMat.emissiveIntensity = 0.1 + dusk * 1.8
    tailMat.emissiveIntensity = 0.1 + dusk * 1.2
    crownMat.emissiveIntensity = 0.6 + night * 1.2
    beaconMat.emissiveIntensity = 0.4 + (Math.sin(f.elapsed * 3) > 0 ? 1.4 : 0)
    canopyMat.color.setHex(SEASON_CANOPY[f.season])

    // Signals: 24 s cycle, axes 12 s out of phase (visual only)
    const cycle = f.elapsed % 24
    ;[0, 1].forEach(axis => {
      const t = (cycle + axis * 12) % 24
      const state = t < 10 ? 2 : t < 12 ? 1 : 0
      axisMats[axis].forEach((m, k) => { m.emissiveIntensity = k === state ? 1.8 : 0.08 })
    })

    // Cars: car-following with yield to player, pedestrians, and signalized junctions.
    const byLoop = new Map<number, Car[]>()
    for (const c of cars) { const l = byLoop.get(c.loopIndex) ?? []; l.push(c); byLoop.set(c.loopIndex, l) }
    const signalState = (axis: number) => {
      const t = (cycle + axis * 12) % 24
      return t < 10 ? 2 : t < 12 ? 1 : 0 // 2 green, 1 amber, 0 red
    }
    for (const [loopIndex, list] of byLoop) {
      const loop = plan.carLoops[loopIndex].loop
      list.sort((a, b) => a.s - b.s)
      for (let i = 0; i < list.length; i++) {
        const car = list[i], ahead = list[(i + 1) % list.length]
        let gap = ahead.s - car.s - car.length
        if (list.length === 1) gap = loop.length
        if (gap < 0) gap += loop.length
        let target = Math.min(car.speed, Math.max(0, (gap - 3) * 1.4))
        const look = sampleLoop(loop, car.s + 5.5)
        if (f.player && Math.hypot(look.x - f.player.x, look.z - f.player.z) < 3) target = 0
        // Yield to ambient pedestrians near the vehicle path / crossings.
        for (const w of walkers) {
          if (!w.mesh.visible) continue
          const dx = w.mesh.position.x - look.x
          const dz = w.mesh.position.z - look.z
          if ((dx * dx + dz * dz) < 3.2 * 3.2) { target = 0; break }
        }
        if (target > 0 && f.npcs?.length) {
          for (const npc of f.npcs) {
            const dx = npc.x - look.x
            const dz = npc.z - look.z
            if ((dx * dx + dz * dz) < 3.4 * 3.4) { target = 0; break }
          }
        }
        // Basic junction control: stop before intersection when signal is red/amber for this travel axis.
        // Axis 0 governs east-west travel, axis 1 governs north-south travel (matches signal phase offset).
        const movingEastWest = Math.abs(Math.sin(look.yaw)) > Math.abs(Math.cos(look.yaw))
        const axis = movingEastWest ? 0 : 1
        const state = signalState(axis)
        if (state !== 2) {
          for (const node of signalNodes) {
            const dx = node.x - look.x
            const dz = node.z - look.z
            const along = movingEastWest ? (dx * Math.sign(Math.sin(look.yaw) || 1)) : (dz * Math.sign(Math.cos(look.yaw) || 1))
            const lateral = movingEastWest ? Math.abs(dz) : Math.abs(dx)
            if (lateral < half + 1.2 && along > 0 && along < 5.5) {
              // amber allows clear-out if already very close/inside; otherwise stop.
              if (state === 0 || along > 1.8) { target = 0; break }
            }
          }
        }
        // Deadlock recovery: if blocked too long with clear space ahead, creep forward slowly.
        if (target <= 0.05 && gap > car.length + 2.5) car.blockedFor += f.dt
        else car.blockedFor = 0
        if (car.blockedFor > 6) target = Math.max(target, Math.min(1.2, car.speed * 0.25))
        const v = Math.min(target, car.speed)
        car.s = (car.s + v * f.dt) % loop.length
        const pos = sampleLoop(loop, car.s)
        car.mesh.position.set(pos.x, 0, pos.z)
        car.mesh.rotation.y = pos.yaw
        const fx = Math.sin(pos.yaw) * 1.2, fz = Math.cos(pos.yaw) * 1.2
        car.collider.ax = pos.x - fx; car.collider.az = pos.z - fz
        car.collider.bx = pos.x + fx; car.collider.bz = pos.z + fz
      }
    }

    for (const w of walkers) {
      const visible = walkerVisible(w.index, daylight)
      w.mesh.visible = visible
      const here = sampleLoop(w.loop, w.s)
      let distance: number | null = null
      let bearing = 0
      if (f.player && visible) {
        const dx = f.player.x - here.x, dz = f.player.z - here.z
        distance = Math.hypot(dx, dz)
        bearing = wrapAngle(Math.atan2(dx, dz) - here.yaw)
      }
      let carHazard = 1
      if (visible) {
        for (const car of cars) {
          const dx = car.mesh.position.x - here.x
          const dz = car.mesh.position.z - here.z
          const d = Math.hypot(dx, dz)
          if (d < 4.5) {
            const rel = wrapAngle(Math.atan2(dx, dz) - here.yaw)
            if (Math.abs(rel) < 1.2) { carHazard = 0; break }
            if (d < 2.2) carHazard = Math.min(carHazard, 0.25)
          }
        }
      }
      const st = stepWalkerBehaviour(w.state, { dt: f.dt, distance, bearing, weather: f.weather })
      const speedScale = st.speedScale * carHazard
      w.s = (w.s + w.speed * speedScale * f.dt) % w.loop.length
      w.gait += f.dt * 5.5 * w.speed * speedScale
      const pos = sampleLoop(w.loop, w.s)
      const stride = Math.min(1, speedScale)
      const swing = Math.sin(w.gait + w.phase) * 0.55 * stride
      w.mesh.position.set(pos.x, 0.015 + Math.abs(Math.sin(w.gait + w.phase)) * 0.025 * stride, pos.z)
      w.mesh.rotation.y = pos.yaw + st.bodyYaw
      w.head.rotation.y = st.headYaw - st.bodyYaw
      w.legs[0].rotation.x = swing
      w.legs[1].rotation.x = -swing
      w.arms[0].rotation.x = -swing * 0.8
      w.arms[1].rotation.x = swing * 0.8 * (1 - st.wave)
      w.arms[1].rotation.z = st.wave * (2.5 + Math.sin(f.elapsed * 10) * 0.3)
    }
  }

  const dispose = () => {
    const geos = new Set<THREE.BufferGeometry>(), mats = new Set<THREE.Material>()
    group.traverse(o => {
      const m = o as THREE.Mesh
      if (m.geometry) geos.add(m.geometry)
      if (Array.isArray(m.material)) m.material.forEach(x => mats.add(x))
      else if (m.material) mats.add(m.material)
    })
    geos.forEach(g => g.dispose())
    mats.forEach(m => m.dispose())
    textures?.map.dispose(); textures?.emissive.dispose()
  }

  return {
    group, plan, colliders: [...cityColliders(plan), ...fashion.colliders], venues: fashion.venues, carColliders, update, dispose,
    inspectWalkers: () => walkers.map(w => ({ mood: w.state.mood, x: w.mesh.position.x, z: w.mesh.position.z, visible: w.mesh.visible, speedScale: w.state.speedScale })),
    stats: { buildings: plan.lots.length, cars: cars.length, pedestrians: walkers.length, lamps: plan.lamps.length, trees: plan.trees.length, crossings: plan.crossings.length },
  }
}
