import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'

/**
 * Street base, skyline and street props for the Lane (Pack 2, F2.3/F2.4).
 *
 * Extracted from scene.ts (which was over the 500-line budget) and extended:
 * the street/road/lamps moved here verbatim, then café tables, planters,
 * bins, a bicycle, poster boards, a window display, background skyline
 * silhouettes and rain puddles were added. Everything is procedural
 * (Three.js primitives + canvas textures, see report/ar-vr/ASSETS.md) and repeated
 * geometry/materials are shared module constants so draw-call growth stays
 * small. Solid props push colliders onto the shared list in scene.ts.
 */

const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1)
const UNIT_SPHERE = new THREE.SphereGeometry(0.5, 12, 9)
const UNIT_CYLINDER = new THREE.CylinderGeometry(0.5, 0.5, 1, 14)
const WINDOW_PLANE = new THREE.PlaneGeometry(0.9, 1.25)

// Shared material per appearance: props repeat colours heavily, and each
// distinct material is a separate GPU program/state switch at draw time.
const MATERIAL_CACHE = new Map<string, THREE.MeshStandardMaterial>()
const mat = (color: number, roughness = 0.85, metalness = 0) => {
  const key = `${color}:${roughness}:${metalness}`
  let material = MATERIAL_CACHE.get(key)
  if (!material) {
    material = new THREE.MeshStandardMaterial({ color, roughness, metalness })
    MATERIAL_CACHE.set(key, material)
  }
  return material
}

function box(w: number, h: number, d: number, material: THREE.Material, x: number, y: number, z: number, ry = 0) {
  const mesh = new THREE.Mesh(UNIT_BOX, material)
  mesh.scale.set(w, h, d)
  mesh.position.set(x, y, z)
  mesh.rotation.y = ry
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function seg(colliders: WallCollider[], ax: number, az: number, bx: number, bz: number) {
  colliders.push({ ax, az, bx, bz, r: 0.16 })
}

/** Deterministic 0..1 hash (same family as laneClock.dayHash). */
function hash(n: number): number {
  let x = (Math.floor(n) + 1) * 2654435761
  x = (x ^ (x >>> 15)) >>> 0
  x = (x * 2246822519) >>> 0
  x = (x * 2654435761) >>> 0
  return ((x * 2246822519) >>> 0) / 4294967296
}

/**
 * Street plane, road with centre dashes, and lamps. The lamp rhythm is
 * unchanged from scene.ts: alternate lamps carry a real PointLight, the
 * rest are emissive heads only (the Lane's main frame-cost saving).
 * Returns the road material so rain can wet it (F2.4).
 */
export function buildStreetBase(scene: THREE.Object3D): { roadMaterial: THREE.MeshStandardMaterial } {
  const street = new THREE.Mesh(new THREE.PlaneGeometry(230, 262), mat(0x232836, 1))
  street.rotation.x = -Math.PI / 2
  // Just above the environment ground plane (-0.02) to avoid z-fighting.
  // Sized for the whole district (Lane + avenues at x=±48 + North Avenue
  // at z=-84 and the venue lots beyond them).
  street.position.set(0, -0.005, -50)
  street.receiveShadow = true
  scene.add(street)

  const roadMaterial = mat(0x323947, 0.95)
  const road = new THREE.Mesh(new THREE.PlaneGeometry(8, 44), roadMaterial)
  road.rotation.x = -Math.PI / 2
  road.position.set(0, 0.01, -13)
  road.receiveShadow = true
  scene.add(road)

  const dashMat = mat(0xcbb27d, 0.8)
  for (let z = 4; z > -34; z -= 4) {
    scene.add(box(0.18, 0.02, 1.4, dashMat, 0, 0.03, z))
  }

  const postMat = mat(0x2b2e37, 0.6, 0.4)
  const baseMat = mat(0x9d8254, 0.85)
  const lampHeadMat = new THREE.MeshStandardMaterial({ color: 0xffd79b, emissive: 0xffbe78, emissiveIntensity: 1.6, roughness: 0.5 })
  let lampIndex = 0
  for (const x of [-5.2, 5.2]) {
    for (let z = 1; z > -34; z -= 8) {
      scene.add(box(0.12, 0.06, 0.12, baseMat, x, 0.04, z))
      scene.add(box(0.15, 5.2, 0.15, postMat, x, 2.6, z))
      if (lampIndex % 2 === 0) {
        const glow = new THREE.PointLight(0xffc078, 4, 9, 2)
        glow.position.set(x, 5.2, z)
        scene.add(glow)
      }
      scene.add(box(0.75, 0.18, 0.75, lampHeadMat, x, 5.1, z))
      lampIndex++
    }
  }
  return { roadMaterial }
}

/**
 * Background skyline: a ring of distant blocks beyond the fog start so the
 * spawn view has a third depth layer (foreground props → Lane buildings →
 * skyline). Lit windows reuse the neighbourhood's shared emissive material
 * via a single InstancedMesh. Deterministic placement (hash-seeded).
 */
export function buildSkyline(
  scene: THREE.Object3D,
  litWindowMaterial: THREE.MeshStandardMaterial,
): void {
  const blockMat = mat(0x2c3242, 1)
  const group = new THREE.Group()
  group.name = 'lane-skyline'
  const windowMats: THREE.Matrix4[] = []
  const m4 = new THREE.Matrix4()
  const quat = new THREE.Quaternion()
  const pos = new THREE.Vector3()
  const scl = new THREE.Vector3(1, 1, 1)
  const up = new THREE.Vector3(0, 1, 0)

  const blockMats: THREE.Matrix4[] = []
  const addBlock = (x: number, z: number, w: number, d: number, h: number, seed: number, faceRy: number) => {
    // R2 A2: skyline blocks are one InstancedMesh (28 boxes → 1 call).
    blockMats.push(new THREE.Matrix4().compose(
      new THREE.Vector3(x, h / 2, z), new THREE.Quaternion(), new THREE.Vector3(w, h, d)))
    quat.setFromAxisAngle(up, faceRy)
    const cols = Math.max(2, Math.floor(w / 2.4))
    for (let c = 0; c < cols; c++) {
      for (let r = 0; r < Math.floor(h / 2.6); r++) {
        if (hash(seed * 31 + c * 7 + r * 13) < 0.45) continue
        const lx = -w / 2 + (c + 0.5) * (w / cols)
        const ly = 1.6 + r * 2.6
        const local = new THREE.Vector3(lx, ly, d / 2 + 0.06).applyAxisAngle(up, faceRy)
        pos.set(x + local.x, ly, z + local.z)
        m4.compose(pos, quat, scl)
        windowMats.push(m4.clone())
      }
    }
  }

  for (let i = 0; i < 16; i++) {
    const x = -62 + i * 8 + hash(i * 3) * 3
    const h = 9 + hash(i * 7 + 1) * 13
    // North Avenue now occupies z≈-84..-94 and its venue lots run to z≈-120;
    // the skyline stands beyond them.
    addBlock(x, -138 - hash(i * 5) * 8, 6 + hash(i * 11) * 4, 6, h, i, 0)
  }
  for (let i = 0; i < 6; i++) {
    const z = 18 - i * 22
    const h = 8 + hash(i * 17 + 2) * 11
    // Beyond the outer venue lots (which reach x≈±84).
    addBlock(-98 - hash(i * 19) * 6, z, 6, 6 + hash(i * 23) * 4, h, 100 + i, Math.PI / 2)
    addBlock(98 + hash(i * 29 + 4) * 6, z - 4, 6, 6 + hash(i * 31) * 4, h * 0.9, 200 + i, -Math.PI / 2)
  }

  if (blockMats.length) {
    const blocks = new THREE.InstancedMesh(UNIT_BOX, blockMat, blockMats.length)
    blockMats.forEach((matrix, index) => blocks.setMatrixAt(index, matrix))
    blocks.instanceMatrix.needsUpdate = true
    group.add(blocks)
  }
  if (windowMats.length) {
    const windows = new THREE.InstancedMesh(WINDOW_PLANE, litWindowMaterial, windowMats.length)
    windowMats.forEach((matrix, index) => windows.setMatrixAt(index, matrix))
    windows.instanceMatrix.needsUpdate = true
    group.add(windows)
  }
  scene.add(group)
}

/** Canvas poster texture (runtime-generated; 1px fallback under node tests). */
function posterTexture(title: string, sub: string, bg: string, fg: string): THREE.Texture {
  if (typeof document === 'undefined') {
    const tex = new THREE.DataTexture(new Uint8Array([36, 29, 22, 255]), 1, 1)
    tex.needsUpdate = true
    return tex
  }
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 384
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, 256, 384)
  ctx.strokeStyle = fg
  ctx.lineWidth = 5
  ctx.strokeRect(14, 14, 228, 356)
  ctx.fillStyle = fg
  ctx.textAlign = 'center'
  ctx.font = '600 34px Georgia, serif'
  ctx.fillText(title, 128, 150)
  ctx.font = '16px Inter, sans-serif'
  ctx.fillText(sub, 128, 190)
  // Simple garment-silhouette motif: two hanging shapes.
  ctx.fillRect(88, 230, 26, 70)
  ctx.fillRect(142, 230, 26, 70)
  ctx.beginPath()
  ctx.moveTo(88, 230)
  ctx.lineTo(128, 208)
  ctx.lineTo(168, 230)
  ctx.stroke()
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

export interface StreetPropsResult {
  /** Shared puddle material; WorldCanvas raises opacity in rain (F2.4). */
  puddleMaterial: THREE.MeshStandardMaterial
  /** Window-display garment materials; WorldCanvas tints them to the weekly trend (Pack 7). */
  displayMaterials: THREE.MeshStandardMaterial[]
}

/**
 * Foreground street dressing: café tables on the east pavement, planters,
 * bins, a leaning bicycle, poster boards and a lit window display —
 * the foreground layer of the Pack 2 spawn screenshot. Solid pieces push
 * colliders; flush wall pieces don't.
 */
export function buildStreetProps(scene: THREE.Object3D, colliders: WallCollider[]): StreetPropsResult {
  const group = new THREE.Group()
  group.name = 'lane-props'
  const woodMat = mat(0x8f6448, 0.8)
  const darkMetal = mat(0x2b2e37, 0.6, 0.4)
  const shrubMat = mat(0x4f8a68, 0.95)
  const binMat = mat(0x33524f, 0.7, 0.2)

  // Café tables: round top + pedestal + two chairs, east pavement by the café.
  for (const z of [-10.2, -12.4, -14.6]) {
    const table = new THREE.Mesh(UNIT_CYLINDER, woodMat)
    table.scale.set(1.1, 0.06, 1.1)
    table.position.set(6.9, 0.74, z)
    table.castShadow = true
    table.receiveShadow = true
    group.add(table)
    const leg = new THREE.Mesh(UNIT_CYLINDER, darkMetal)
    leg.scale.set(0.08, 0.72, 0.08)
    leg.position.set(6.9, 0.37, z)
    group.add(leg)
    group.add(box(0.45, 0.05, 0.45, woodMat, 6.15, 0.46, z - 0.3))
    group.add(box(0.45, 0.55, 0.05, woodMat, 5.95, 0.75, z - 0.3))
    group.add(box(0.45, 0.05, 0.45, woodMat, 7.65, 0.46, z + 0.3))
    group.add(box(0.05, 0.55, 0.45, woodMat, 7.85, 0.75, z + 0.3))
    seg(colliders, 6.35, z - 0.55, 6.35, z + 0.55)
    seg(colliders, 7.45, z - 0.55, 7.45, z + 0.55)
  }

  // Planters along both pavements (clear of doorways and the spawn view axis).
  for (const [x, z] of [[-5.9, 0.5], [-5.9, -17], [5.9, -2], [5.9, -19]] as const) {
    group.add(box(1.5, 0.55, 0.6, mat(0x6b4a3a, 0.9), x, 0.28, z))
    for (const off of [-0.4, 0.15, 0.55]) {
      const shrub = new THREE.Mesh(UNIT_SPHERE, shrubMat)
      shrub.scale.set(0.55, 0.5, 0.55)
      shrub.position.set(x + off, 0.78, z + (off % 0.3))
      shrub.castShadow = true
      group.add(shrub)
    }
    seg(colliders, x - 0.8, z, x + 0.8, z)
  }

  // Litter bins.
  for (const [x, z] of [[5.6, -6], [-5.6, -14]] as const) {
    const bin = new THREE.Mesh(UNIT_CYLINDER, binMat)
    bin.scale.set(0.55, 0.85, 0.55)
    bin.position.set(x, 0.43, z)
    bin.castShadow = true
    group.add(bin)
    const lid = new THREE.Mesh(UNIT_CYLINDER, darkMetal)
    lid.scale.set(0.62, 0.08, 0.62)
    lid.position.set(x, 0.89, z)
    group.add(lid)
    seg(colliders, x - 0.3, z, x + 0.3, z)
  }

  // Bicycle leaning on the west pavement: two torus wheels + frame tubes.
  const bike = new THREE.Group()
  const tyreMat = mat(0x1a171d, 0.9)
  const frameMat = mat(0x8d3f3a, 0.45, 0.5)
  for (const wx of [-0.42, 0.42]) {
    const wheel = new THREE.Mesh(new THREE.TorusGeometry(0.3, 0.035, 8, 20), tyreMat)
    wheel.position.set(wx, 0.3, 0)
    wheel.castShadow = true
    bike.add(wheel)
  }
  const tube = (x1: number, y1: number, x2: number, y2: number) => {
    const len = Math.hypot(x2 - x1, y2 - y1)
    const bar = new THREE.Mesh(UNIT_CYLINDER, frameMat)
    bar.scale.set(0.05, len, 0.05)
    bar.position.set((x1 + x2) / 2, (y1 + y2) / 2, 0)
    bar.rotation.z = Math.atan2(x2 - x1, y2 - y1) * -1
    bike.add(bar)
  }
  tube(-0.42, 0.3, -0.05, 0.62)
  tube(-0.05, 0.62, 0.34, 0.66)
  tube(0.34, 0.66, 0.42, 0.3)
  tube(-0.42, 0.3, 0.1, 0.34)
  bike.position.set(-5.85, 0, -5)
  bike.rotation.z = 0.16
  bike.rotation.y = Math.PI / 2
  group.add(bike)
  seg(colliders, -5.85, -5.55, -5.85, -4.45)

  // Poster boards flush on opposite building fronts.
  const posters: Array<[string, string, string, string, number, number, number]> = [
    ['ATELIER', 'spring showing', '#241d16', '#d8b98a', 8.52, -18, -Math.PI / 2],
    ['CAFÉ LANE', 'morning coffee', '#1d2b26', '#e9dcc6', -8.52, -14, Math.PI / 2],
  ]
  for (const [title, sub, bg, fg, x, z, ry] of posters) {
    const board = new THREE.Mesh(
      new THREE.PlaneGeometry(1.25, 1.85),
      new THREE.MeshStandardMaterial({ map: posterTexture(title, sub, bg, fg), roughness: 0.85 }),
    )
    board.position.set(x, 1.7, z)
    board.rotation.y = ry
    group.add(board)
  }

  // Window display: frame, coloured garment blocks and a glass sheen.
  group.add(box(0.18, 2.1, 3.4, mat(0x3d2c22, 0.7), -8.55, 1.35, -22))
  const displayCols = [0x8d3f3a, 0xd8b98a, 0x33524f]
  const displayMaterials = displayCols.map(color => mat(color, 0.85))
  displayMaterials.forEach((material, i) => {
    group.add(box(0.1, 1.5, 0.62, material, -8.42, 1.3, -23 + i * 1.0))
  })
  const glass = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 1.9),
    new THREE.MeshStandardMaterial({ color: 0xbfd4e2, roughness: 0.12, metalness: 0.1, transparent: true, opacity: 0.28 }),
  )
  glass.position.set(-8.38, 1.35, -22)
  glass.rotation.y = Math.PI / 2
  group.add(glass)

  // Rain puddles: glossy flattened discs on the road (opacity driven by weather).
  const puddleMaterial = new THREE.MeshStandardMaterial({
    color: 0x5a6f8a, roughness: 0.05, metalness: 0.35, transparent: true, opacity: 0,
  })
  const puddleSpots: [number, number, number, number][] = [[-1.6, -6, 2.4, 1.2], [1.8, -14, 3.0, 1.5], [-1.2, -20, 2.2, 1.1], [2.2, -3, 1.8, 0.9], [0.4, -9.5, 2.6, 1.3], [-0.8, -17, 2.2, 1.1]]
  const puddles = new THREE.InstancedMesh(UNIT_CYLINDER, puddleMaterial, puddleSpots.length)
  puddleSpots.forEach(([x, z, sx, sz], i) => puddles.setMatrixAt(i, new THREE.Matrix4().compose(
    new THREE.Vector3(x, 0.025, z), new THREE.Quaternion(), new THREE.Vector3(sx, 0.015, sz))))
  puddles.instanceMatrix.needsUpdate = true
  puddles.receiveShadow = true
  group.add(puddles)

  scene.add(group)
  return { puddleMaterial, displayMaterials }
}


/**
 * Walk-in wardrobe rail (Pack 5, F5.1): chrome rail with five hanging
 * garments on hangers plus a folded shelf, standing in front of the bedroom
 * wardrobe (west wall). Colours are the starter-capsule palette so the rail
 * reads as *your* clothes; the interactive catalogue lives in the Wardrobe
 * drawer (WYA is the one wardrobe store). Returns the interact point in
 * front of the rail.
 */
export function buildWardrobeRail(scene: THREE.Object3D): THREE.Vector3 {
  const group = new THREE.Group()
  group.name = 'walk-in-wardrobe'
  const chrome = mat(0xb9bec7, 0.35, 0.8)
  const wood = mat(0x8f6448, 0.8)
  // Rail along Z at x=-4.02, from z=13.1 to z=15.5, at head height.
  const rail = new THREE.Mesh(UNIT_CYLINDER, chrome)
  rail.scale.set(0.05, 2.4, 0.05)
  rail.rotation.x = Math.PI / 2
  rail.position.set(-4.02, 1.95, 14.3)
  rail.castShadow = true
  group.add(rail)
  for (const z of [13.15, 15.45]) {
    const post = new THREE.Mesh(UNIT_CYLINDER, chrome)
    post.scale.set(0.05, 1.95, 0.05)
    post.position.set(-4.02, 0.98, z)
    group.add(post)
  }
  const garmentCols = [0xc68b59, 0x7a1f2b, 0xd9b99b, 0x23202a, 0x33524f]
  garmentCols.forEach((color, i) => {
    const z = 13.45 + i * 0.42
    // Hanger: hook + triangular arms (two slanted slim boxes).
    const hook = box(0.03, 0.16, 0.03, chrome, -4.02, 1.9, z)
    group.add(hook)
    for (const side of [-1, 1]) {
      const arm = box(0.03, 0.03, 0.34, wood, -4.02, 1.8, z + side * 0.08)
      arm.rotation.x = side * 0.5
      group.add(arm)
    }
    // Garment body hanging from the bar.
    const garment = box(0.14, 0.85, 0.4, mat(color, 0.95), -4.02, 1.32, z)
    group.add(garment)
  })
  // Folded shelf above the rail with stacked knits.
  group.add(box(0.34, 0.05, 2.4, wood, -4.02, 2.12, 14.3))
  const foldCols = [0xd8b98a, 0x8d3f3a, 0xe9dcc6]
  foldCols.forEach((color, i) => {
    group.add(box(0.26, 0.11, 0.5, mat(color, 0.95), -4.02, 2.2, 13.7 + i * 0.62))
  })
  scene.add(group)
  return new THREE.Vector3(-3.55, 0, 14.3)
}

/** Map plan units (10 x 8) into the house footprint (x -4.6..4.6, z 2.4..19.6). */
export function planToWorld(px: number, pz: number): { x: number; z: number } {
  return {
    x: -4.6 + (clamp01(px / 10)) * 9.2,
    z: 2.4 + (clamp01(pz / 8)) * 17.2,
  }
}

function clamp01(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0
}

/** Stylised furniture mesh per kind (Pack 6 build mode). Colours from the item. */
export function buildFurnitureMesh(kind: string, colorHex: string): THREE.Group {
  const group = new THREE.Group()
  group.name = `furniture-${kind}`
  const color = Number.parseInt(colorHex.replace('#', ''), 16) || 0x8f6448
  const body = mat(color, 0.85)
  const dark = mat(0x3a2d25, 0.8)
  switch (kind) {
    case 'sofa':
      group.add(box(1.6, 0.45, 0.7, body, 0, 0.32, 0))
      group.add(box(1.6, 0.55, 0.18, body, 0, 0.75, -0.28))
      group.add(box(0.18, 0.62, 0.7, body, -0.72, 0.5, 0))
      group.add(box(0.18, 0.62, 0.7, body, 0.72, 0.5, 0))
      break
    case 'table':
      group.add(box(1.1, 0.06, 0.7, body, 0, 0.62, 0))
      group.add(box(0.08, 0.6, 0.08, dark, -0.45, 0.3, -0.25))
      group.add(box(0.08, 0.6, 0.08, dark, 0.45, 0.3, -0.25))
      group.add(box(0.08, 0.6, 0.08, dark, -0.45, 0.3, 0.25))
      group.add(box(0.08, 0.6, 0.08, dark, 0.45, 0.3, 0.25))
      break
    case 'chair':
      group.add(box(0.45, 0.05, 0.45, body, 0, 0.45, 0))
      group.add(box(0.45, 0.55, 0.05, body, 0, 0.72, -0.22))
      break
    case 'lamp': {
      const pole = new THREE.Mesh(UNIT_CYLINDER, dark)
      pole.scale.set(0.06, 1.3, 0.06)
      pole.position.y = 0.65
      group.add(pole)
      const shade = new THREE.Mesh(
        new THREE.ConeGeometry(0.28, 0.3, 16, 1, true),
        new THREE.MeshStandardMaterial({ color, emissive: 0xffc98a, emissiveIntensity: 0.7, roughness: 0.7 }),
      )
      shade.position.y = 1.42
      group.add(shade)
      break
    }
    case 'plant': {
      const pot = new THREE.Mesh(UNIT_CYLINDER, mat(0x8d3f3a, 0.9))
      pot.scale.set(0.3, 0.32, 0.3)
      pot.position.y = 0.16
      group.add(pot)
      const bush = new THREE.Mesh(UNIT_SPHERE, mat(0x4f8a68, 0.95))
      bush.scale.set(0.5, 0.55, 0.5)
      bush.position.y = 0.62
      bush.castShadow = true
      group.add(bush)
      break
    }
    case 'frame':
      group.add(box(0.7, 0.9, 0.05, dark, 0, 0.95, 0))
      group.add(box(0.56, 0.76, 0.06, body, 0, 0.95, 0.005))
      group.add(box(0.08, 0.5, 0.08, dark, 0, 0.25, 0))
      break
    case 'desk':
      group.add(box(1.3, 0.06, 0.65, body, 0, 0.72, 0))
      group.add(box(0.5, 0.68, 0.6, dark, -0.38, 0.36, 0))
      group.add(box(0.08, 0.72, 0.6, dark, 0.6, 0.36, 0))
      break
    case 'shelf':
      group.add(box(0.9, 1.5, 0.3, body, 0, 0.75, 0))
      group.add(box(0.78, 0.04, 0.24, dark, 0, 0.85, 0.04))
      group.add(box(0.78, 0.04, 0.24, dark, 0, 0.4, 0.04))
      break
    case 'rug':
      group.add(box(1.6, 0.03, 1.1, body, 0, 0.02, 0))
      break
    case 'wardrobe':
      group.add(box(0.95, 1.9, 0.5, body, 0, 0.95, 0))
      group.add(box(0.03, 1.7, 0.03, dark, 0, 0.95, 0.26))
      break
    case 'workbench':
      group.add(box(1.5, 0.08, 0.75, body, 0, 0.82, 0))
      group.add(box(0.1, 0.8, 0.65, dark, -0.62, 0.4, 0))
      group.add(box(0.1, 0.8, 0.65, dark, 0.62, 0.4, 0))
      group.add(box(0.34, 0.22, 0.3, dark, -0.35, 0.97, 0))
      break
    case 'decorative workshop':
      group.add(box(1.3, 0.08, 0.7, body, 0, 0.8, 0))
      group.add(box(0.09, 0.78, 0.6, dark, -0.52, 0.39, 0))
      group.add(box(0.09, 0.78, 0.6, dark, 0.52, 0.39, 0))
      group.add(box(0.5, 0.35, 0.08, body, 0, 1.15, -0.28))
      break
    default:
      group.add(box(0.5, 0.5, 0.5, body, 0, 0.25, 0))
  }
  group.traverse(obj => {
    const mesh = obj as THREE.Mesh
    if (mesh.isMesh) mesh.castShadow = true
  })
  return group
}

/** Hidden garden-nook chest behind the café (Pack 10 secret, F10.8). */
export function buildGardenSecret(scene: THREE.Object3D): THREE.Vector3 {
  const group = new THREE.Group()
  group.name = 'garden-secret'
  const wood = mat(0x6b4a3a, 0.85)
  const gold = mat(0xd8b98a, 0.4, 0.7)
  group.add(box(0.72, 0.42, 0.48, wood, 6.9, 0.21, -16.8, 0.5))
  group.add(box(0.76, 0.1, 0.52, gold, 6.9, 0.46, -16.8, 0.5))
  group.add(box(0.14, 0.18, 0.05, gold, 6.62, 0.3, -16.58, 0.5))
  const flowerCols = [0xe08aa8, 0xd8b98a, 0x7fbfa8, 0x9e1b32]
  flowerCols.forEach((color, i) => {
    const angle = (i / flowerCols.length) * Math.PI * 2
    const flower = new THREE.Mesh(UNIT_SPHERE, mat(color, 0.9))
    flower.scale.set(0.22, 0.18, 0.22)
    flower.position.set(6.9 + Math.cos(angle) * 0.75, 0.22, -16.8 + Math.sin(angle) * 0.75)
    flower.castShadow = true
    group.add(flower)
  })
  const bush = new THREE.Mesh(UNIT_SPHERE, mat(0x4f8a68, 0.95))
  bush.scale.set(1.1, 0.8, 1.1)
  bush.position.set(7.5, 0.35, -17.6)
  bush.castShadow = true
  group.add(bush)
  // R2 polish delight: fireflies drifting over the nook after dark
  // (WorldCanvas toggles visibility at night; deterministic scatter).
  const flyCount = 42
  const flyPos = new Float32Array(flyCount * 3)
  for (let i = 0; i < flyCount; i++) {
    const a = i * 2.39996 // golden-angle scatter, no Math.random
    const r = 0.5 + (i % 7) * 0.32
    flyPos[i * 3] = 6.9 + Math.cos(a) * r
    flyPos[i * 3 + 1] = 0.35 + ((i * 37) % 11) * 0.11
    flyPos[i * 3 + 2] = -16.8 + Math.sin(a) * r
  }
  const flyGeo = new THREE.BufferGeometry()
  flyGeo.setAttribute('position', new THREE.BufferAttribute(flyPos, 3))
  const fireflies = new THREE.Points(flyGeo, new THREE.PointsMaterial({
    color: 0xffd98a, size: 0.09, sizeAttenuation: true,
    transparent: true, opacity: 0.85, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }))
  fireflies.name = 'garden-fireflies'
  fireflies.visible = false
  group.add(fireflies)
  scene.add(group)
  return new THREE.Vector3(6.9, 0, -16.8)
}

/** Stylised companion pet mesh (Pack 10, F10.4): dog / cat / bird by species. */
export function buildPetMesh(species: string, coatHex: string, accessory: string): THREE.Group {
  const group = new THREE.Group()
  group.name = `pet-${species}`
  const coat = Number.parseInt(coatHex.replace('#', ''), 16) || 0xc9a96e
  const bodyMat = mat(coat, 0.95)
  const darkMat = mat(0x2a2320, 0.9)
  const ball = (r: number, x: number, y: number, z: number, material: THREE.Material = bodyMat, sy?: number) => {
    const mesh = new THREE.Mesh(UNIT_SPHERE, material)
    mesh.scale.set(r * 2, (sy ?? r) * 2, r * 2)
    mesh.position.set(x, y, z)
    mesh.castShadow = true
    group.add(mesh)
    return mesh
  }
  if (species === 'cat') {
    ball(0.16, 0, 0.3, 0, bodyMat, 0.13)
    ball(0.13, 0, 0.48, 0.14)
    for (const side of [-1, 1]) {
      const ear = new THREE.Mesh(new THREE.ConeGeometry(0.055, 0.12, 6), bodyMat)
      ear.position.set(side * 0.09, 0.63, 0.14)
      ear.castShadow = true
      group.add(ear)
    }
    const tail = new THREE.Mesh(UNIT_CYLINDER, bodyMat)
    tail.scale.set(0.05, 0.34, 0.05)
    tail.position.set(0, 0.48, -0.2)
    tail.rotation.x = -0.5
    group.add(tail)
    for (const [x, z] of [[-0.09, 0.1], [0.09, 0.1]] as const) {
      const leg = new THREE.Mesh(UNIT_CYLINDER, bodyMat)
      leg.scale.set(0.05, 0.22, 0.05)
      leg.position.set(x, 0.1, z)
      group.add(leg)
    }
  } else if (species === 'bird') {
    ball(0.14, 0, 0.34, 0, bodyMat, 0.12)
    ball(0.1, 0, 0.52, 0.1)
    const beak = new THREE.Mesh(new THREE.ConeGeometry(0.045, 0.14, 8), mat(0xe0a86a, 0.6))
    beak.rotation.x = Math.PI / 2
    beak.position.set(0, 0.5, 0.24)
    group.add(beak)
    for (const side of [-1, 1]) {
      const wing = box(0.03, 0.16, 0.3, bodyMat, side * 0.16, 0.36, -0.02)
      wing.rotation.z = side * 0.5
      group.add(wing)
    }
    group.add(box(0.16, 0.03, 0.22, darkMat, 0, 0.3, -0.2))
  } else {
    // dog (default)
    ball(0.2, 0, 0.34, 0, bodyMat, 0.16)
    ball(0.15, 0, 0.52, 0.2)
    ball(0.09, 0, 0.46, 0.34, mat(0xe8dcc8, 0.95), 0.07)
    for (const side of [-1, 1]) {
      group.add(box(0.06, 0.18, 0.1, darkMat, side * 0.15, 0.52, 0.2))
    }
    const tail = new THREE.Mesh(UNIT_CYLINDER, bodyMat)
    tail.scale.set(0.045, 0.26, 0.045)
    tail.position.set(0, 0.48, -0.24)
    tail.rotation.x = 0.8
    group.add(tail)
    for (const [x, z] of [[-0.11, 0.13], [0.11, 0.13], [-0.11, -0.13], [0.11, -0.13]] as const) {
      const leg = new THREE.Mesh(UNIT_CYLINDER, bodyMat)
      leg.scale.set(0.06, 0.26, 0.06)
      leg.position.set(x, 0.13, z)
      group.add(leg)
    }
  }
  // Accessories
  if (accessory === 'collar' || accessory === 'bandana') {
    const collar = new THREE.Mesh(new THREE.TorusGeometry(0.14, 0.02, 8, 20), mat(0x9e1b32, 0.6))
    collar.rotation.x = Math.PI / 2.4
    collar.position.set(0, species === 'bird' ? 0.46 : 0.44, species === 'bird' ? 0.06 : 0.16)
    group.add(collar)
    if (accessory === 'bandana') {
      const bib = new THREE.Mesh(new THREE.ConeGeometry(0.11, 0.16, 4), mat(0xe08aa8, 0.9))
      bib.rotation.x = Math.PI
      bib.position.set(0, species === 'bird' ? 0.4 : 0.36, species === 'bird' ? 0.12 : 0.24)
      group.add(bib)
    }
  } else if (accessory === 'hat') {
    const brim = new THREE.Mesh(UNIT_CYLINDER, mat(0xd8b98a, 0.85))
    brim.scale.set(0.24, 0.02, 0.24)
    brim.position.set(0, species === 'bird' ? 0.62 : 0.64, species === 'bird' ? 0.1 : 0.2)
    const crown = new THREE.Mesh(UNIT_CYLINDER, mat(0xd8b98a, 0.85))
    crown.scale.set(0.13, 0.14, 0.13)
    crown.position.set(0, (species === 'bird' ? 0.62 : 0.64) + 0.07, species === 'bird' ? 0.1 : 0.2)
    group.add(brim, crown)
  }
  return group
}

/** Festival bunting strung across the Lane (visible on festival days, Pack 10 bonus). */
export function buildFestivalBunting(scene: THREE.Object3D): THREE.Group {
  const group = new THREE.Group()
  group.name = 'festival-bunting'
  const cols = [0xe08aa8, 0xd8b98a, 0x7fbfa8, 0xe0a86a, 0xb49ae0]
  for (const z of [-6, -16]) {
    const rope = new THREE.Mesh(UNIT_CYLINDER, mat(0x3a2d25, 0.9))
    rope.scale.set(0.03, 11, 0.03)
    rope.rotation.z = Math.PI / 2
    rope.position.set(0, 5.4, z)
    group.add(rope)
    for (let i = 0; i < 11; i++) {
      const x = -5 + i
      const sag = Math.sin((i / 10) * Math.PI) * -0.5
      const flag = new THREE.Mesh(new THREE.ConeGeometry(0.22, 0.4, 4), mat(cols[i % cols.length], 0.9))
      flag.rotation.x = Math.PI
      flag.rotation.y = Math.PI / 4
      flag.position.set(x, 5.15 + sag, z)
      group.add(flag)
    }
  }
  group.visible = false
  scene.add(group)
  return group
}
