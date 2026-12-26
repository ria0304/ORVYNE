import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { WallCollider } from '../../lib/collision'

/**
 * The neighbourhood that flanks ORVYNE Lane (Packs 1–2).
 *
 * Procedural only — no third-party assets (see report/ar-vr/ASSETS.md). Pack 2
 * structured the buildings beyond plain boxes: stone plinths, framed
 * windows, bay windows, chimneys, hip or flat roofs, and a canvas-painted
 * café sign. Roughly half the windows share one emissive "lit" material
 * whose intensity WorldCanvas raises at night. Front colliders stay at
 * |x| = FRONT_X − 0.15 (bays get their own), so movement is unchanged.
 */

export interface NeighbourhoodResult {
  /** Shared window material; raise emissiveIntensity at night. */
  litWindowMaterial: THREE.MeshStandardMaterial
  /** Tree/planter foliage materials tinted by season (Pack 10 polish). */
  leafMaterials: THREE.MeshStandardMaterial[]
  /** Bench spots the player can sit on (shape mirrors scene.SeatSpot). */
  seats: { id: string; label: string; x: number; z: number; yaw: number; surfaceY: number }[]
  /** Boutique interact points (shop terminal / trial-room terminal), if built. */
  boutique: { terminal: { x: number; z: number }; trial: { x: number; z: number } } | null
  /** Café counter interact point, if built. */
  cafe: { x: number; z: number } | null
}

function signTexture(text: string, sub = ''): THREE.Texture {
  // Node test environment has no document: fall back to a 1px texture so
  // headless unit tests can still construct the neighbourhood.
  if (typeof document === 'undefined') {
    const tex = new THREE.DataTexture(new Uint8Array([36, 29, 22, 255]), 1, 1)
    tex.needsUpdate = true
    return tex
  }
  const canvas = document.createElement('canvas')
  canvas.width = 1024
  canvas.height = 256
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#241d16'
  ctx.fillRect(0, 0, 1024, 256)
  const grad = ctx.createLinearGradient(0, 0, 1024, 0)
  grad.addColorStop(0, '#c9a24a')
  grad.addColorStop(0.5, '#f4dfb8')
  grad.addColorStop(1, '#c9a24a')
  ctx.strokeStyle = grad
  ctx.lineWidth = 6
  ctx.strokeRect(14, 14, 996, 228)
  ctx.fillStyle = '#f4dfb8'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = '600 92px Georgia, serif'
  ctx.fillText(text, 512, sub ? 104 : 128)
  if (sub) {
    ctx.fillStyle = 'rgba(216,185,138,0.72)'
    ctx.font = '500 30px Inter, sans-serif'
    ctx.fillText(sub, 512, 198)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

const mat = (color: number, roughness = 0.85, metalness = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness })

/** Striped awning canvas (runtime-generated; 1px fallback under node tests).
 *  Cached by colour pair (R2 A2): lots reuse the same two palettes, and each
 *  uncached call uploaded a duplicate GPU texture. */
const stripeCache = new Map<string, THREE.Texture>()
function stripeTexture(a: string, b: string): THREE.Texture {
  const key = `${a}|${b}`
  const hit = stripeCache.get(key)
  if (hit) return hit
  const tex = makeStripeTexture(a, b)
  stripeCache.set(key, tex)
  return tex
}

function makeStripeTexture(a: string, b: string): THREE.Texture {
  if (typeof document === 'undefined') {
    const tex = new THREE.DataTexture(new Uint8Array([141, 63, 58, 255]), 1, 1)
    tex.needsUpdate = true
    return tex
  }
  const canvas = document.createElement('canvas')
  canvas.width = 128
  canvas.height = 32
  const ctx = canvas.getContext('2d')!
  for (let i = 0; i < 8; i++) {
    ctx.fillStyle = i % 2 === 0 ? a : b
    ctx.fillRect(i * 16, 0, 16, 32)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.wrapS = THREE.RepeatWrapping
  return texture
}

/** One shared unit box scaled per mesh (R2 A2: a fresh BoxGeometry per
 *  box() inflated renderer.info.memory.geometries by hundreds). */
const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1)
const UNIT_SPHERE = new THREE.SphereGeometry(1, 12, 9)
const TRUNK_CYL = new THREE.CylinderGeometry(0.13, 0.26, 2.7, 7)
const ROOF_CONE = new THREE.ConeGeometry(1, 1, 4, 1)

function box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number) {
  const mesh = new THREE.Mesh(UNIT_BOX, material)
  mesh.scale.set(w, h, d)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

/** Deterministic 0..1 hash (same family as laneClock.dayHash). */
function hash(n: number): number {
  let x = (Math.floor(n) + 1) * 2654435761
  x = (x ^ (x >>> 15)) >>> 0
  x = (x * 2246822519) >>> 0
  x = (x ^ (x >>> 13)) >>> 0
  return x / 4294967296
}

interface Lot { z: number; depth: number; cafe?: boolean }

const LOTS: Lot[] = [
  { z: 8, depth: 8 },
  { z: -2, depth: 9 },
  { z: -12, depth: 8 },
  { z: -22, depth: 9 },
]

const WALL_COLORS = [0x4a4356, 0x584a44, 0x3f4f46, 0x56443c, 0x434a5e, 0x51465e, 0x4a5042, 0x5c4740]
export const FRONT_X = 8.7
const CENTRE_X = 11.3
const WIDTH = 5.2


const GARMENT_COLORS = [0xc68b59, 0x5a3e2b, 0xe9dcc6, 0x6e2b35, 0x23202a, 0x4a6b8a, 0x3f6b56, 0xa9522f, 0xd9b99b, 0x8d3f3a]

function railBar(scene: THREE.Object3D, material: THREE.Material, x: number, z: number, length: number, alongZ: boolean) {
  const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.035, length, 10), material)
  bar.position.set(x, 1.68, z)
  if (alongZ) bar.rotation.x = Math.PI / 2
  else bar.rotation.z = Math.PI / 2
  bar.castShadow = true
  scene.add(bar)
  for (const end of [-1, 1] as const) {
    const px = alongZ ? x : x + end * (length / 2)
    const pz = alongZ ? z + end * (length / 2) : z
    scene.add(box(0.09, 1.68, 0.09, material, px, 0.84, pz))
    scene.add(box(0.4, 0.07, 0.4, material, px, 0.035, pz))
  }
}

function hangingGarment(scene: THREE.Object3D, hangerMat: THREE.Material, x: number, z: number, color: number, alongZ: boolean, index: number) {
  const cloth = mat(color, 0.92)
  const garment = alongZ
    ? box(0.07, 0.95, 0.5, cloth, x, 1.02, z)
    : box(0.5, 0.95, 0.07, cloth, x, 1.02, z)
  scene.add(garment)
  // Hanger: stem + two angled shoulders meeting at the rail hook point.
  const stemY = 1.58
  scene.add(box(0.035, 0.16, 0.035, hangerMat, x, stemY, z))
  for (const dir of [-1, 1] as const) {
    const bar = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.46, 0.045), hangerMat)
    if (alongZ) {
      bar.position.set(x, 1.47, z + dir * 0.13)
      bar.rotation.x = dir * 0.72
    } else {
      bar.position.set(x + dir * 0.13, 1.47, z)
      bar.rotation.z = -dir * 0.72
    }
    bar.castShadow = true
    scene.add(bar)
  }
  void index
}

/**
 * The Lane Boutique: a hollow walk-in showroom built into the west lot at
 * z=-2. Clothing rails carry garments on hangers (same palette language as
 * the wardrobe tiles), a counter terminal opens the shop catalogue, and a
 * curtained trial room at the back holds the TryOn fitting terminal.
 */
function buildBoutique(
  scene: THREE.Object3D,
  colliders: WallCollider[],
  lot: Lot,
  wall: THREE.Material,
  height: number,
): { terminal: { x: number; z: number }; trial: { x: number; z: number } } {
  const frontX = -FRONT_X
  const backX = frontX - WIDTH
  const cx = (frontX + backX) / 2
  const z0 = lot.z - lot.depth / 2
  const z1 = lot.z + lot.depth / 2
  const doorGap = { a: lot.z - 0.8, b: lot.z + 0.8 }

  // Shell: front segments with a door gap, back/side walls, roof, floor.
  const segLenA = doorGap.a - z0
  const segLenB = z1 - doorGap.b
  scene.add(box(0.22, height, segLenA, wall, frontX, height / 2, z0 + segLenA / 2))
  scene.add(box(0.22, height, segLenB, wall, frontX, height / 2, doorGap.b + segLenB / 2))
  scene.add(box(0.22, height - 3.1, doorGap.b - doorGap.a, wall, frontX, 3.1 + (height - 3.1) / 2, lot.z))
  scene.add(box(0.22, height, lot.depth, wall, backX, height / 2, lot.z))
  scene.add(box(WIDTH, height, 0.22, wall, cx, height / 2, z0))
  scene.add(box(WIDTH, height, 0.22, wall, cx, height / 2, z1))
  const roof = box(WIDTH + 0.5, 0.25, lot.depth + 0.5, mat(0x2e2a38, 0.9), cx, height + 0.12, lot.z)
  roof.castShadow = false
  scene.add(roof)
  scene.add(box(WIDTH, 0.06, lot.depth, mat(0x5a4133, 1), cx, 0.03, lot.z))
  const rug = new THREE.Mesh(new THREE.PlaneGeometry(3.6, 6.4), mat(0x6e3c34, 1))
  rug.rotation.x = -Math.PI / 2
  rug.position.set(cx, 0.075, lot.z)
  rug.receiveShadow = true
  scene.add(rug)

  // Transparent shopfront glass either side of the door + a gold sign.
  const glass = new THREE.MeshStandardMaterial({ color: 0xbfd9e8, transparent: true, opacity: 0.28, roughness: 0.12, metalness: 0.1 })
  scene.add(box(0.08, 2.6, segLenA - 0.4, glass, frontX + 0.1, 1.5, z0 + segLenA / 2))
  scene.add(box(0.08, 2.6, segLenB - 0.4, glass, frontX + 0.1, 1.5, doorGap.b + segLenB / 2))
  const sign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.6, 0.85),
    new THREE.MeshStandardMaterial({ map: signTexture('LANE BOUTIQUE', 'ORVYNE'), emissive: 0xd8b98a, emissiveIntensity: 0.35, roughness: 0.5 }),
  )
  sign.rotation.y = Math.PI / 2
  sign.position.set(frontX + 0.18, 3.85, lot.z)
  scene.add(sign)
  scene.add(box(0.9, 0.12, 2.0, mat(0x8a7a63, 1), frontX + 0.5, 0.06, lot.z))

  // Rails of hanging clothes (front rail A, back rail B, south rail C).
  const steel = mat(0x9aa2ad, 0.35, 0.7)
  railBar(scene, steel, -9.9, -2, 7.2, true)
  for (let i = 0; i < 12; i++) hangingGarment(scene, steel, -9.9, -5.55 + i * 0.62, GARMENT_COLORS[i % GARMENT_COLORS.length], true, i)
  railBar(scene, steel, -13.2, -1, 5.6, true)
  for (let i = 0; i < 9; i++) hangingGarment(scene, steel, -13.2, -3.7 + i * 0.62, GARMENT_COLORS[(i + 3) % GARMENT_COLORS.length], true, i)
  railBar(scene, steel, -11.2, 1.9, 3.0, false)
  for (let i = 0; i < 5; i++) hangingGarment(scene, steel, -12.5 + i * 0.62, 1.9, GARMENT_COLORS[(i + 6) % GARMENT_COLORS.length], false, i)
  colliders.push(
    { ax: -9.9, az: z0 + 0.8, bx: -9.9, bz: z1 - 0.8, r: 0.16 },
    { ax: -13.2, az: -3.9, bx: -13.2, bz: 1.9, r: 0.16 },
    { ax: -12.7, az: 1.72, bx: -9.7, bz: 1.72, r: 0.16 },
  )

  // Mannequins near the front glass.
  for (const [mx, mz] of [[-10.9, 1.2], [-12.2, -4.4]] as const) {
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.32, 0.06, 18), steel)
    base.position.set(mx, 0.03, mz)
    scene.add(base)
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1.1, 10), steel)
    pole.position.set(mx, 0.6, mz)
    scene.add(pole)
    const torso = new THREE.Mesh(new THREE.SphereGeometry(0.42, 18, 14), mat(0xe9dcc6, 0.8))
    torso.scale.set(0.75, 1.15, 0.5)
    torso.position.set(mx, 1.5, mz)
    torso.castShadow = true
    scene.add(torso)
    colliders.push({ ax: mx - 0.3, az: mz, bx: mx + 0.3, bz: mz, r: 0.16 })
  }

  // Counter with the shop terminal screen, by the door.
  scene.add(box(0.85, 1.05, 2.4, mat(0x3a2d25, 0.8), -9.7, 0.53, -3.6))
  scene.add(box(1.0, 0.08, 2.6, mat(0xd9cdb8, 0.5), -9.7, 1.1, -3.6))
  const screen = box(0.06, 0.42, 0.58, new THREE.MeshStandardMaterial({ color: 0x0d2028, emissive: 0x7fb4a8, emissiveIntensity: 1.3, roughness: 0.3 }), -9.55, 1.38, -3.6)
  scene.add(screen)
  colliders.push(
    { ax: -9.28, az: -4.8, bx: -9.28, bz: -2.4, r: 0.16 },
    { ax: -10.12, az: -4.8, bx: -10.12, bz: -2.4, r: 0.16 },
  )

  // Trial room (back corner): partitions, curtain, mirror, TryOn pedestal, bench.
  const innerWall = mat(0x5b4c63, 0.9)
  scene.add(box(0.16, 3.1, 1.6, innerWall, -11.8, 1.55, -5.7))
  scene.add(box(2.1, 3.1, 0.16, innerWall, -12.85, 1.55, -4.2))
  scene.add(box(0.08, 2.3, 0.75, mat(0x6e2b35, 1), -11.8, 1.15, -4.55))
  colliders.push(
    { ax: -11.8, az: -6.5, bx: -11.8, bz: -4.9, r: 0.16 },
    { ax: -13.9, az: -4.2, bx: -11.8, bz: -4.2, r: 0.16 },
  )
  scene.add(box(0.07, 1.9, 1.1, mat(0xcfe0ea, 0.12, 0.6), backX + 0.16, 1.5, -5.3))
  scene.add(box(0.55, 1.05, 0.55, mat(0x2b2a31, 0.6, 0.3), -12.5, 0.53, -5.9))
  const tryonScreen = box(0.52, 0.38, 0.06, new THREE.MeshStandardMaterial({ color: 0x1a1428, emissive: 0xe08aa8, emissiveIntensity: 1.4, roughness: 0.3 }), -12.5, 1.32, -5.9)
  tryonScreen.rotation.x = -0.35
  scene.add(tryonScreen)
  scene.add(box(1.15, 0.45, 0.42, mat(0x8f6448, 0.85), -13.15, 0.23, -4.75))
  colliders.push({ ax: -12.8, az: -5.9, bx: -12.2, bz: -5.9, r: 0.16 })
  const trialRug = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 1.9), mat(0x33524f, 1))
  trialRug.rotation.x = -Math.PI / 2
  trialRug.position.set(-12.8, 0.075, -5.3)
  scene.add(trialRug)

  // Pendant lights + one real light for the room.
  for (const pz of [-4.5, -2, 0.5]) {
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.17, 14, 10), new THREE.MeshStandardMaterial({ color: 0xffe2ae, emissive: 0xffc98a, emissiveIntensity: 1.8, roughness: 0.4 }))
    bulb.position.set(cx, 3.3, pz)
    scene.add(bulb)
    scene.add(box(0.04, 2.0, 0.04, mat(0x2b2a31, 0.6, 0.3), cx, 4.35, pz))
  }
  scene.add(new THREE.PointLight(0xffd9a0, 7, 11, 2).translateX(cx).translateY(3.1).translateZ(lot.z))

  // Shell colliders (door gap stays open; glass faces are solid).
  colliders.push(
    { ax: -8.55, az: z0, bx: -8.55, bz: doorGap.a, r: 0.16 },
    { ax: -8.55, az: doorGap.b, bx: -8.55, bz: z1, r: 0.16 },
    { ax: backX + 0.05, az: z0, bx: backX + 0.05, bz: z1, r: 0.16 },
    { ax: backX, az: z0, bx: frontX, bz: z0, r: 0.16 },
    { ax: backX, az: z1, bx: frontX, bz: z1, r: 0.16 },
  )
  return { terminal: { x: -9.55, z: -3.6 }, trial: { x: -12.5, z: -5.6 } }
}


/**
 * Café Mara: the east lot at z=-12 as a hollow walk-in room — glass
 * shopfront, counter, round tables with chairs you can sit at.
 */
function buildCafe(
  scene: THREE.Object3D,
  colliders: WallCollider[],
  lot: Lot,
  wall: THREE.Material,
  height: number,
): { point: { x: number; z: number }; seats: { id: string; label: string; x: number; z: number; yaw: number; surfaceY: number }[] } {
  const frontX = FRONT_X
  const backX = frontX + WIDTH
  const cx = (frontX + backX) / 2
  const z0 = lot.z - lot.depth / 2
  const z1 = lot.z + lot.depth / 2
  const doorGap = { a: lot.z - 0.8, b: lot.z + 0.8 }
  const segLenA = doorGap.a - z0
  const segLenB = z1 - doorGap.b
  scene.add(box(0.22, height, segLenA, wall, frontX, height / 2, z0 + segLenA / 2))
  scene.add(box(0.22, height, segLenB, wall, frontX, height / 2, doorGap.b + segLenB / 2))
  scene.add(box(0.22, height - 3.1, doorGap.b - doorGap.a, wall, frontX, 3.1 + (height - 3.1) / 2, lot.z))
  scene.add(box(0.22, height, lot.depth, wall, backX, height / 2, lot.z))
  scene.add(box(WIDTH, height, 0.22, wall, cx, height / 2, z0))
  scene.add(box(WIDTH, height, 0.22, wall, cx, height / 2, z1))
  const roof = box(WIDTH + 0.5, 0.25, lot.depth + 0.5, mat(0x2e2a38, 0.9), cx, height + 0.12, lot.z)
  roof.castShadow = false
  scene.add(roof)
  scene.add(box(WIDTH, 0.06, lot.depth, mat(0x4a3428, 1), cx, 0.03, lot.z))
  const glass = new THREE.MeshStandardMaterial({ color: 0xbfd9e8, transparent: true, opacity: 0.28, roughness: 0.12, metalness: 0.1 })
  scene.add(box(0.08, 2.6, segLenA - 0.4, glass, frontX - 0.1, 1.5, z0 + segLenA / 2))
  scene.add(box(0.08, 2.6, segLenB - 0.4, glass, frontX - 0.1, 1.5, doorGap.b + segLenB / 2))
  const awning = box(1.5, 0.1, 4.8, new THREE.MeshStandardMaterial({ map: stripeTexture('#8d3f3a', '#e9dcc6'), roughness: 0.85 }), frontX - 0.75, 2.75, lot.z)
  awning.rotation.z = -0.3
  scene.add(awning)
  const sign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 0.75),
    new THREE.MeshStandardMaterial({ map: signTexture('CAFÉ MARA', 'EST. ON THE LANE'), emissive: 0xd8b98a, emissiveIntensity: 0.35, roughness: 0.5 }),
  )
  sign.rotation.y = -Math.PI / 2
  sign.position.set(frontX - 0.18, 3.85, lot.z)
  scene.add(sign)
  scene.add(box(0.9, 0.12, 2.0, mat(0x8a7a63, 1), frontX - 0.5, 0.06, lot.z))
  colliders.push(
    { ax: frontX - 0.15, az: z0, bx: frontX - 0.15, bz: doorGap.a, r: 0.16 },
    { ax: frontX - 0.15, az: doorGap.b, bx: frontX - 0.15, bz: z1, r: 0.16 },
    { ax: backX - 0.05, az: z0, bx: backX - 0.05, bz: z1, r: 0.16 },
    { ax: frontX, az: z0, bx: backX, bz: z0, r: 0.16 },
    { ax: frontX, az: z1, bx: backX, bz: z1, r: 0.16 },
  )

  // Counter along the back (east) wall + menu board + pastry boxes.
  scene.add(box(0.9, 1.05, 3.6, mat(0x3a2d25, 0.8), 13.0, 0.53, lot.z))
  scene.add(box(1.05, 0.08, 3.8, mat(0xd9cdb8, 0.5), 13.0, 1.1, lot.z))
  scene.add(box(0.07, 1.0, 2.4, mat(0x141b22, 0.4), backX - 0.16, 2.3, lot.z))
  for (let i = 0; i < 3; i++) {
    scene.add(box(0.35, 0.28, 0.5, mat(GARMENT_COLORS[i % GARMENT_COLORS.length], 0.85), 13.35, 1.28, lot.z - 0.9 + i * 0.9))
  }
  colliders.push({ ax: 12.48, az: lot.z - 1.8, bx: 12.48, bz: lot.z + 1.8, r: 0.16 })

  // Round tables with chairs; every chair is a sittable spot.
  const seats: { id: string; label: string; x: number; z: number; yaw: number; surfaceY: number }[] = []
  const tableMat = mat(0xc59b72, 0.65)
  const chairMat = mat(0x6b4a33, 0.85)
  const tables: [number, number][] = [[10.8, -9.8], [12.3, -13.6], [10.6, -14.8]]
  const chairSpots: [number, number, number][] = [
    [10.0, -9.8, -Math.PI / 2], [11.6, -9.8, Math.PI / 2],
    [11.5, -13.6, -Math.PI / 2], [12.3, -12.8, Math.PI],
    [9.8, -14.8, -Math.PI / 2], [10.6, -15.55, 0],
  ]
  for (const [tx, tz] of tables) {
    const top = new THREE.Mesh(new THREE.CylinderGeometry(0.58, 0.58, 0.06, 22), tableMat)
    top.position.set(tx, 0.74, tz)
    top.castShadow = true
    top.receiveShadow = true
    scene.add(top)
    const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.09, 0.72, 10), mat(0x2b2e37, 0.6, 0.3))
    leg.position.set(tx, 0.37, tz)
    scene.add(leg)
    const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.055, 0.1, 12), mat(0xf4efe7, 0.4))
    cup.position.set(tx + 0.2, 0.82, tz - 0.15)
    scene.add(cup)
    colliders.push({ ax: tx - 0.55, az: tz, bx: tx + 0.55, bz: tz, r: 0.16 })
  }
  chairSpots.forEach(([chx, chz, yaw], i) => {
    scene.add(box(0.45, 0.07, 0.45, chairMat, chx, 0.46, chz))
    scene.add(box(0.08, 0.45, 0.08, mat(0x2b2e37, 0.6, 0.3), chx, 0.22, chz))
    // Chair back sits opposite the facing direction.
    const backOff = 0.24
    const bx = chx + Math.sin(yaw) * backOff
    const bz = chz + Math.cos(yaw) * backOff
    const back = Math.abs(Math.sin(yaw)) > 0.5
      ? box(0.07, 0.55, 0.45, chairMat, bx, 0.75, chz)
      : box(0.45, 0.55, 0.07, chairMat, chx, 0.75, bz)
    scene.add(back)
    seats.push({ id: `cafe-chair-${i}`, label: 'Café chair', x: chx, z: chz, yaw, surfaceY: 0.48 })
  })
  for (const pz of [-10.6, -13.4]) {
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), new THREE.MeshStandardMaterial({ color: 0xffe2ae, emissive: 0xffc98a, emissiveIntensity: 1.8, roughness: 0.4 }))
    bulb.position.set(11.8, 3.1, pz)
    scene.add(bulb)
    scene.add(box(0.04, 1.6, 0.04, mat(0x2b2a31, 0.6, 0.3), 11.8, 3.95, pz))
  }
  scene.add(new THREE.PointLight(0xffd9a0, 6, 10, 2).translateX(11.8).translateY(2.9).translateZ(lot.z))
  scene.add(box(0.35, 2.2, 0.35, mat(0x33524f, 0.9), 13.4, 1.1, -15.2))
  return { point: { x: 12.0, z: lot.z }, seats }
}

export function buildNeighbourhood(scene: THREE.Object3D, colliders: WallCollider[]): NeighbourhoodResult {
  const litWindowMaterial = new THREE.MeshStandardMaterial({
    color: 0xffd79b, emissive: 0xffb45e, emissiveIntensity: 0.12, roughness: 0.4,
  })
  const darkGlass = mat(0x141e28, 0.25, 0.4)
  const trim = mat(0x8a6f4d, 0.6, 0.3)
  const doorMat = mat(0x1d1a20, 0.7)
  const plinthMat = mat(0x2b2723, 0.95)
  const roofMats = [mat(0x2c3038, 0.9), mat(0x6e3a30, 0.9)]
  // R2 A2: materials whose static lot boxes are merged into one mesh per
  // material before returning (14 lots × ~9 boxes → ~12 draw calls). Wall
  // materials are added per lot below; boutique/café shells share the lot
  // wall material, so they merge too. Interior props use their own
  // materials and are untouched.
  // Hip-roof cones are deliberately excluded: they stay individual meshes
  // (≤8, one per lot) so the roofline test's cone count stays meaningful.
  const mergeMats = new Set<THREE.Material>([darkGlass, trim, doorMat, plinthMat])
  const shopAwningMat = new THREE.MeshStandardMaterial({ map: stripeTexture('#4a3b52', '#d8b98a'), roughness: 0.85 })
  mergeMats.add(shopAwningMat)
  const wallMats = new Set<THREE.Material>()
  let lotIndex = 0
  // Window frames and panes are the most repeated meshes in the Lane, so
  // they are collected here and emitted as a handful of InstancedMeshes
  // after the lot loop (the draw-call win named in PERFORMANCE.md).
  const windowTrimMatrices: THREE.Matrix4[] = []
  const litPaneMatrices: THREE.Matrix4[] = []
  const darkPaneMatrices: THREE.Matrix4[] = []
  const bayTrimMatrices: THREE.Matrix4[] = []
  const bayLitMatrices: THREE.Matrix4[] = []
  const bayDarkMatrices: THREE.Matrix4[] = []
  const collect = (list: THREE.Matrix4[], x: number, y: number, z: number) => {
    list.push(new THREE.Matrix4().makeTranslation(x, y, z))
  }
  let boutique: NeighbourhoodResult['boutique'] = null
  let cafe: NeighbourhoodResult['cafe'] = null
  const cafeSeats: NeighbourhoodResult['seats'] = []
  for (const side of [-1, 1] as const) {
    for (const lot of LOTS) {
      // Priority 1 district: the z=-22 lots become the connector streets to
      // East/West Avenues, and the west z=-12 lot becomes the Museum facade
      // site — both are built by district.ts, so no lot building here.
      if (lot.z === -22 || (side === -1 && lot.z === -12)) { lotIndex++; continue }
      const isCafe = side === 1 && lot.z === -12
      const isBoutique = side === -1 && lot.z === -2
      const height = isBoutique ? 5.4 : 5 + hash(lotIndex * 7 + (side > 0 ? 3 : 0)) * 5
      const wall = mat(WALL_COLORS[lotIndex % WALL_COLORS.length], 0.92)
      mergeMats.add(wall)
      wallMats.add(wall)
      const cx = side * CENTRE_X
      const frontX = side * FRONT_X
      const windowX = side * (FRONT_X - 0.06)

      // R2 A2: boutique/café interiors do not cast shadows (their shells
      // merge into the wall meshes below, which cast as building masses).
      const beforeInnards = new Set(scene.children)
      if (isBoutique) {
        boutique = buildBoutique(scene, colliders, lot, wall, height)
      } else if (isCafe) {
        const built = buildCafe(scene, colliders, lot, wall, height)
        cafe = built.point
        cafeSeats.push(...built.seats)
      } else {
        scene.add(box(WIDTH, height, lot.depth, wall, cx, height / 2, lot.z))
      }
      if (isBoutique || isCafe) {
        for (const child of scene.children) {
          if (beforeInnards.has(child)) continue
          child.traverse(obj => {
            const mesh = obj as THREE.Mesh
            if (mesh.isMesh) mesh.castShadow = false
          })
        }
      }
      // Stone plinth (front face flush with the collider line) and a
      // cornice line above the ground floor.
      // R2 A2: plinth/cornice are ground-hugging trim — no shadow cast
      // (the building mass + roof carry the lot's shadow).
      if (!isBoutique && !isCafe) {
        const plinth = box(WIDTH + 0.3, 0.7, lot.depth + 0.3, plinthMat, cx, 0.35, lot.z)
        plinth.castShadow = false
        scene.add(plinth)
      }
      const cornice = box(0.18, 0.22, lot.depth, trim, frontX - side * 0.08, 3.1, lot.z)
      cornice.castShadow = false
      scene.add(cornice)

      // Roof: hip (4-sided cone scaled to the lot) or a flat parapet cap.
      const flatRoof = isBoutique || isCafe ? true : hash(lotIndex * 11 + 4) < 0.35
      const roofH = 1.6 + hash(lotIndex * 13 + 2) * 1.3
      if (flatRoof) {
        scene.add(box(WIDTH + 0.5, 0.35, lot.depth + 0.5, trim, cx, height + 0.17, lot.z))
      } else {
        const roof = new THREE.Mesh(ROOF_CONE, roofMats[lotIndex % roofMats.length])
        roof.rotation.y = Math.PI / 4
        roof.scale.set((WIDTH + 0.9) / (2 * 0.7071), roofH, (lot.depth + 0.9) / (2 * 0.7071))
        roof.position.set(cx, height + roofH / 2 - 0.06, lot.z)
        roof.castShadow = true
        roof.receiveShadow = true
        scene.add(roof)
      }
      if (!isBoutique && !isCafe && hash(lotIndex * 17 + 6) < 0.75) {
        const chimneyTop = flatRoof ? height + 0.85 : height + roofH * 0.45
        const chimneyZ = lot.z - lot.depth / 4
        scene.add(box(0.55, 1.3, 0.55, plinthMat, cx + side * 1.1, chimneyTop, chimneyZ))
        scene.add(box(0.8, 0.18, 0.8, trim, cx + side * 1.1, chimneyTop + 0.7, chimneyZ))
      }

      // Front door with a step, offset along the lot. (The boutique has a
      // real walk-in doorway instead.)
      if (!isBoutique && !isCafe) {
        const doorZ = lot.z + lot.depth / 2 - 1.4
        const door = box(0.14, 2.3, 1.05, doorMat, windowX, 1.15, doorZ)
        door.castShadow = false
        scene.add(door)
        const step = box(0.9, 0.16, 1.4, trim, frontX - side * 0.5, 0.08, doorZ)
        step.castShadow = false
        scene.add(step)
      }

      // Bay window on some lots: protrudes toward the Lane with its own
      // panes, cap and front collider (the lot-front collider stays).
      if (!isCafe && !isBoutique && hash(lotIndex * 19 + 8) < 0.45) {
        const bayZ = lot.z - lot.depth / 4
        const bayWall = mat(WALL_COLORS[(lotIndex + 3) % WALL_COLORS.length], 0.9)
        mergeMats.add(bayWall)
        wallMats.add(bayWall)
        scene.add(box(1.15, 3.5, 2.3, bayWall, frontX - side * 0.42, 1.75, bayZ))
        const bayCap = box(1.45, 0.18, 2.55, trim, frontX - side * 0.42, 3.58, bayZ)
        bayCap.castShadow = false
        scene.add(bayCap)
        for (const y of [1.15, 2.6]) {
          const litBay = hash(lotIndex * 23 + y * 7) < 0.5
          collect(bayTrimMatrices, frontX - side * 0.98, y, bayZ)
          collect(litBay ? bayLitMatrices : bayDarkMatrices, frontX - side * 1.02, y, bayZ)
        }
        colliders.push({
          ax: side * (FRONT_X - 1.05), az: bayZ - 1.15,
          bx: side * (FRONT_X - 1.05), bz: bayZ + 1.15, r: 0.16,
        })
      }

      // Window grid on the Lane face. Cafe lot gets a shopfront instead.
      const floors = Math.max(1, Math.floor((height - 3.2) / 2.1))
      for (let floor = 0; floor < floors; floor++) {
        const y = 4.1 + floor * 2.1
        if (y > height - 0.9) break
        for (let col = 0; col < 3; col++) {
          const z = lot.z - lot.depth / 2 + 1.6 + col * ((lot.depth - 3.2) / 2)
          const lit = hash(lotIndex * 131 + floor * 17 + col * 7 + (side > 0 ? 1 : 0)) < 0.45
          // Trim frame sits just behind the pane so a border shows around it.
          collect(windowTrimMatrices, side * (FRONT_X - 0.03), y, z)
          collect(lit ? litPaneMatrices : darkPaneMatrices, windowX, y, z)
        }
      }

      if (isCafe || isBoutique) {
        // Shopfront glass + signage are built by buildCafe/buildBoutique.
      } else if (!isBoutique && hash(lotIndex * 3 + 9) < 0.5) {
        // Ground-floor shop window with a small awning.
        const shopZ = lot.z - lot.depth / 2 + 2
        const shopGlass = box(0.1, 1.7, 2.4, darkGlass, windowX, 1.25, shopZ)
        shopGlass.castShadow = false
        scene.add(shopGlass)
        const awning = box(1.1, 0.08, 2.6, shopAwningMat, frontX - side * 0.55, 2.3, shopZ)
        awning.rotation.z = side * 0.28
        scene.add(awning)
      }

      // Keep the player on the Lane: collide with the whole front face.
      // (The boutique pushes its own shell colliders with a door gap.)
      // Solid lots also get side/back perimeter colliders now that the
      // wider city bounds let walkers and cars reach behind the Lane row.
      if (!isBoutique && !isCafe) {
        const z0 = lot.z - lot.depth / 2
        const z1 = lot.z + lot.depth / 2
        colliders.push(
          {
            ax: side * (FRONT_X - 0.15), az: z0,
            bx: side * (FRONT_X - 0.15), bz: z1,
            r: 0.16,
          },
          {
            ax: side * (CENTRE_X + WIDTH / 2 - 0.05), az: z0,
            bx: side * (CENTRE_X + WIDTH / 2 - 0.05), bz: z1,
            r: 0.16,
          },
          {
            ax: side * FRONT_X, az: z0,
            bx: side * (CENTRE_X + WIDTH / 2), bz: z0,
            r: 0.16,
          },
          {
            ax: side * FRONT_X, az: z1,
            bx: side * (CENTRE_X + WIDTH / 2), bz: z1,
            r: 0.16,
          },
        )
      }
      lotIndex++
    }
  }

  const addInstanced = (geometry: THREE.BoxGeometry, material: THREE.Material, matrices: THREE.Matrix4[]) => {
    if (matrices.length === 0) return
    const mesh = new THREE.InstancedMesh(geometry, material, matrices.length)
    for (let i = 0; i < matrices.length; i++) mesh.setMatrixAt(i, matrices[i])
    mesh.instanceMatrix.needsUpdate = true
    mesh.castShadow = true
    mesh.receiveShadow = true
    scene.add(mesh)
  }
  addInstanced(new THREE.BoxGeometry(0.05, 1.5, 1.2), trim, windowTrimMatrices)
  addInstanced(new THREE.BoxGeometry(0.08, 1.25, 0.95), litWindowMaterial, litPaneMatrices)
  addInstanced(new THREE.BoxGeometry(0.08, 1.25, 0.95), darkGlass, darkPaneMatrices)
  addInstanced(new THREE.BoxGeometry(0.06, 1.2, 1.9), trim, bayTrimMatrices)
  addInstanced(new THREE.BoxGeometry(0.08, 1.0, 1.7), litWindowMaterial, bayLitMatrices)
  addInstanced(new THREE.BoxGeometry(0.08, 1.0, 1.7), darkGlass, bayDarkMatrices)

  // Street trees and planters in the gaps between lots. Pack 2: tapered
  // trunks with clustered canopies instead of box-trunk lollipops.
  const trunkMat = mat(0x4a3428, 0.95)
  const leafMats = [mat(0x3e6b55, 0.95), mat(0x4c7a5c, 0.95), mat(0x35604a, 0.95)]
  const planterMat = mat(0x3d3034, 0.9)
  // R2 A2: trees are instanced across the Lane (5 trees × 6 meshes → 5
  // InstancedMeshes). Same positions/scales/materials as the grouped form;
  // seasonal tinting still drives leafMats.
  const treeMats4 = (x: number, y: number, z: number, sx: number, sy: number, sz: number) =>
    new THREE.Matrix4().compose(new THREE.Vector3(x, y, z), new THREE.Quaternion(), new THREE.Vector3(sx, sy, sz))
  const trunkMats: THREE.Matrix4[] = []
  const planterMats: THREE.Matrix4[] = []
  const blobMats: THREE.Matrix4[][] = leafMats.map(() => [])
  let treeIndex = 0
  for (const [x, z] of [[-7.7, 3.2], [7.7, -7], [-7.7, -17], [7.7, -27], [-7.7, -27]] as const) {
    colliders.push({ ax: x - 0.3, az: z, bx: x + 0.3, bz: z, r: 0.16 })
    trunkMats.push(treeMats4(x, 1.35, z, 1, 1, 1))
    planterMats.push(treeMats4(x, 0.25, z, 1.15, 0.5, 1.15))
    const blobs: [number, number, number, number][] = [
      [0, 3.2, 0, 1.05], [0.62, 2.65, 0.25, 0.72], [-0.55, 2.8, -0.3, 0.68], [0.1, 3.75, -0.15, 0.6],
    ]
    blobs.forEach(([bx, by, bz, r], i) => {
      blobMats[(treeIndex + i) % leafMats.length].push(treeMats4(x + bx, by, z + bz, r, r, r))
    })
    treeIndex++
  }
  const addTreeInstanced = (geometry: THREE.BufferGeometry, material: THREE.Material, matrices: THREE.Matrix4[]) => {
    if (matrices.length === 0) return
    const mesh = new THREE.InstancedMesh(geometry, material, matrices.length)
    matrices.forEach((m, i) => mesh.setMatrixAt(i, m))
    mesh.instanceMatrix.needsUpdate = true
    mesh.castShadow = true
    mesh.receiveShadow = true
    scene.add(mesh)
  }
  addTreeInstanced(TRUNK_CYL, trunkMat, trunkMats)
  addTreeInstanced(UNIT_BOX, planterMat, planterMats)
  blobMats.forEach((matrices, i) => addTreeInstanced(UNIT_SPHERE, leafMats[i], matrices))
  const leaf = leafMats[0]
  // Theo's planters at the north Lane.
  for (let i = 0; i < 3; i++) {
    const z = -16.4 - i * 1.6
    colliders.push({ ax: -7.25, az: z, bx: -6.55, bz: z, r: 0.16 })
    scene.add(box(0.7, 0.55, 1.2, mat(0x5a4133, 0.95), -6.9, 0.28, z))
    const bush = new THREE.Mesh(UNIT_SPHERE, leaf)
    bush.scale.setScalar(0.55)
    bush.position.set(-6.9, 0.85, z)
    bush.castShadow = true
    scene.add(bush)
  }
  // Benches facing the Lane — solid, and sittable.
  colliders.push({ ax: 7.5, az: -16.9, bx: 7.5, bz: -15.1, r: 0.16 })
  colliders.push({ ax: -7.5, az: -6.9, bx: -7.5, bz: -5.1, r: 0.16 })
  for (const [x, z] of [[7.8, -16], [-7.8, -6]] as const) {
    scene.add(box(0.55, 0.12, 1.9, mat(0x6b4a33, 0.85), x, 0.48, z))
    scene.add(box(0.12, 0.7, 1.9, mat(0x6b4a33, 0.85), x + (x > 0 ? 0.28 : -0.28), 0.85, z))
    scene.add(box(0.45, 0.45, 0.16, mat(0x2b2e37, 0.7, 0.3), x, 0.22, z - 0.8))
    scene.add(box(0.45, 0.45, 0.16, mat(0x2b2e37, 0.7, 0.3), x, 0.22, z + 0.8))
  }

  // R2 A2 merge pass: every direct-child static box whose material is in
  // mergeMats is baked into one merged mesh per material (see mergeMats).
  // InstancedMeshes (window grids) and grouped props (trees) are skipped.
  {
    const byMat = new Map<THREE.Material, THREE.Mesh[]>()
    for (const child of [...scene.children]) {
      const mesh = child as THREE.Mesh
      if (!mesh.isMesh || mesh instanceof THREE.InstancedMesh) continue
      const material = mesh.material as THREE.Material
      if (!mergeMats.has(material)) continue
      const list = byMat.get(material) ?? []
      list.push(mesh)
      byMat.set(material, list)
    }
    for (const [material, parts] of byMat) {
      if (parts.length < 2) continue
      const geos = parts.map(part => {
        part.updateMatrix()
        const geo = part.geometry.clone()
        geo.applyMatrix4(part.matrix)
        return geo
      })
      const mergedGeo = mergeGeometries(geos, false)
      geos.forEach(geo => geo.dispose())
      if (!mergedGeo) continue
      const merged = new THREE.Mesh(mergedGeo, material)
      merged.castShadow = parts.some(part => part.castShadow) || wallMats.has(material)
      merged.receiveShadow = parts.some(part => part.receiveShadow)
      for (const part of parts) scene.remove(part)
      scene.add(merged)
    }
  }

  return {
    litWindowMaterial,
    leafMaterials: leafMats,
    boutique,
    cafe,
    seats: [
      { id: 'bench-east', label: 'Lane bench', x: 7.8, z: -16, yaw: Math.PI / 2, surfaceY: 0.5 },
      { id: 'bench-west', label: 'Lane bench', x: -7.8, z: -6, yaw: -Math.PI / 2, surfaceY: 0.5 },
      ...cafeSeats,
    ],
  }
}
