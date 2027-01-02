import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'

/**
 * Standing-surface platforms for the Lane world (R2 B1): crates, ledges and
 * the starter house roof the player can jump onto. Pure layout + the
 * `groundHeight` callback the player controller already supports, plus the
 * meshes/colliders that render them.
 *
 * Semantics (chosen so jumps feel fair):
 * - A platform top only becomes the floor when the player's feet are within
 *   STEP_UP below it (`topY <= currentY + STEP_UP`). Walking into a crate at
 *   ground level therefore does not teleport the player up; a hopping player
 *   whose feet cross that band lands on top.
 * - Perimeter colliders carry `yMax = topY - STEP_UP`, so they block entry
 *   while the player's feet are below the step band and stop applying once
 *   the player is jumping/standing over the edge (existing vertical gates
 *   in lib/collision). No sticky walls: rising past the band frees the XZ.
 * - House shell/partition colliders get `yMax = ROOF_TOP - STEP_UP` so the
 *   roof plane is traversable (the player is above every interior wall),
 *   while ground-floor movement inside is unchanged.
 */

export const PLATFORM_STEP_UP = 0.45

export interface PlatformBox {
  id: string
  minX: number
  maxX: number
  minZ: number
  maxZ: number
  topY: number
}

/** Roof slab top surface (scene.ts: slab centre y 4.72, thickness 0.28). */
export const ROOF_TOP_Y = 4.86

export const PLATFORM_BOXES: readonly PlatformBox[] = [
  { id: 'crate-a', minX: 6.0, maxX: 7.2, minZ: 11.9, maxZ: 13.1, topY: 0.55 },
  { id: 'crate-b', minX: 6.0, maxX: 7.2, minZ: 10.4, maxZ: 11.6, topY: 1.1 },
  { id: 'ledge-stone', minX: 5.15, maxX: 6.9, minZ: 7.8, maxZ: 10.4, topY: 1.9 },
  { id: 'ledge-planter', minX: 5.15, maxX: 6.9, minZ: 5.6, maxZ: 7.8, topY: 2.7 },
  { id: 'ledge-gutter', minX: 5.15, maxX: 6.9, minZ: 3.4, maxZ: 5.6, topY: 3.5 },
  { id: 'eaves-board', minX: 5.15, maxX: 6.9, minZ: 1.6, maxZ: 3.4, topY: 4.25 },
  { id: 'house-roof', minX: -5.5, maxX: 5.5, minZ: 1.2, maxZ: 20.8, topY: ROOF_TOP_Y },
]

/** Highest standable top at (x,z) for feet at `currentY`, or 0 (street). */
export function platformGroundAt(
  platforms: readonly PlatformBox[],
  x: number,
  z: number,
  currentY: number,
): number {
  let best = 0
  for (const p of platforms) {
    if (x < p.minX || x > p.maxX || z < p.minZ || z > p.maxZ) continue
    if (p.topY <= currentY + PLATFORM_STEP_UP && p.topY > best) best = p.topY
  }
  return best
}

/** Perimeter wall segments for one platform, gated below its step band. */
export function platformColliders(p: PlatformBox, out: WallCollider[]): void {
  const yMax = p.topY - PLATFORM_STEP_UP
  const seg = (ax: number, az: number, bx: number, bz: number) =>
    out.push({ ax, az, bx, bz, r: 0.16, yMax })
  seg(p.minX, p.minZ, p.maxX, p.minZ)
  seg(p.maxX, p.minZ, p.maxX, p.maxZ)
  seg(p.maxX, p.maxZ, p.minX, p.maxZ)
  seg(p.minX, p.maxZ, p.minX, p.minZ)
}

const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1)
const mat = (color: number, roughness = 0.85, metalness = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness })

function pbox(
  scene: THREE.Object3D,
  x: number, y: number, z: number,
  w: number, h: number, d: number,
  material: THREE.Material,
) {
  const mesh = new THREE.Mesh(UNIT_BOX, material)
  mesh.scale.set(w, h, d)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  scene.add(mesh)
  return mesh
}

function signTexture(text: string, sub: string): THREE.Texture {
  if (typeof document === 'undefined') {
    const tex = new THREE.DataTexture(new Uint8Array([36, 29, 22, 255]), 1, 1)
    tex.needsUpdate = true
    return tex
  }
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 160
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#241d16'
  ctx.fillRect(0, 0, 512, 160)
  ctx.strokeStyle = '#c9a24a'
  ctx.lineWidth = 4
  ctx.strokeRect(8, 8, 496, 144)
  ctx.fillStyle = '#f4dfb8'
  ctx.textAlign = 'center'
  ctx.font = '600 44px Georgia, serif'
  ctx.fillText(text, 256, 74)
  ctx.fillStyle = 'rgba(216,185,138,0.8)'
  ctx.font = '500 22px Inter, sans-serif'
  ctx.fillText(sub.toUpperCase(), 256, 116)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

export interface PlatformsResult {
  platforms: readonly PlatformBox[]
  /** Rooftop chest interact point (on the roof, back-west corner). */
  rooftopChest: THREE.Vector3
}

/**
 * Build the climb-route meshes + colliders and the rooftop dressing.
 * The roof box itself has no mesh here (the house slab already exists);
 * only its standing rect, chimney/parapet colliders, chest and signboard
 * are added. House colliders already in `colliders` are gated to the roof.
 */
export function buildPlatforms(scene: THREE.Object3D, colliders: WallCollider[]): PlatformsResult {
  const group = new THREE.Group()
  group.name = 'rooftop-climb'
  scene.add(group)
  const wood = mat(0x6b4a33, 0.9)
  const woodDark = mat(0x4a3423, 0.95)
  const stone = mat(0x5a5e66, 0.95)
  const stoneTop = mat(0x777d88, 0.9)
  const soilGreen = mat(0x3e6b55, 0.95)

  const crate = (cx: number, cz: number, topY: number) => {
    const h = topY
    pbox(group, cx, h / 2, cz, 1.2, h, 1.2, wood)
    // Corner battens + top straps (chunky readable edges, no textures).
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
      pbox(group, cx + sx * 0.52, h / 2, cz + sz * 0.52, 0.14, h, 0.14, woodDark)
    }
    pbox(group, cx, h - 0.04, cz, 1.26, 0.08, 0.18, woodDark)
    pbox(group, cx, h - 0.04, cz, 0.18, 0.08, 1.26, woodDark)
  }
  crate(6.6, 12.5, 0.55)
  crate(6.6, 11.0, 1.1)

  // Stone plinth ledge (solid to the ground) with a pale cap stone.
  pbox(group, 6.02, 0.9, 9.1, 1.75, 1.8, 2.6, stone)
  pbox(group, 6.02, 1.85, 9.1, 1.85, 0.1, 2.7, stoneTop)
  // Planter pier ledge: stone pier + soil/greenery top.
  pbox(group, 6.02, 1.35, 6.7, 1.6, 2.7, 2.2, stone)
  pbox(group, 6.02, 2.66, 6.7, 1.75, 0.14, 2.3, soilGreen)
  // Gutter plank on wall brackets.
  pbox(group, 6.02, 3.44, 4.5, 1.75, 0.12, 2.2, wood)
  for (const bz of [3.9, 5.1]) pbox(group, 5.5, 3.1, bz, 1.3, 0.55, 0.14, woodDark)
  // Eaves board just below the roofline.
  pbox(group, 6.02, 4.19, 2.5, 1.75, 0.12, 1.8, wood)
  for (const bz of [1.9, 2.5, 3.1]) pbox(group, 5.55, 3.85, bz, 1.2, 0.5, 0.14, woodDark)

  for (const p of PLATFORM_BOXES) {
    if (p.id === 'house-roof') continue
    platformColliders(p, colliders)
  }

  // House colliders: everything inside the house rect stops applying once
  // the player is on the roof (feet above the step band below ROOF_TOP_Y),
  // which keeps interior movement identical at ground level.
  const houseYMax = ROOF_TOP_Y - PLATFORM_STEP_UP
  for (const c of colliders) {
    if (c.yMax !== undefined) continue
    const inside = (x: number, z: number) => x >= -5.6 && x <= 5.6 && z >= 1.0 && z <= 21.0
    if (inside(c.ax, c.az) && inside(c.bx, c.bz)) c.yMax = houseYMax
  }

  // Chimney (visual slab already in scene.ts at (3.4, 5.5, 17.5)): block it
  // only from roof level so the bathroom below is unaffected.
  const chim = { minX: 2.95, maxX: 3.85, minZ: 17.05, maxZ: 17.95 }
  const chimYMin = ROOF_TOP_Y - 0.1
  const cseg = (ax: number, az: number, bx: number, bz: number) =>
    colliders.push({ ax, az, bx, bz, r: 0.16, yMin: chimYMin })
  cseg(chim.minX, chim.minZ, chim.maxX, chim.minZ)
  cseg(chim.maxX, chim.minZ, chim.maxX, chim.maxZ)
  cseg(chim.maxX, chim.maxZ, chim.minX, chim.maxZ)
  cseg(chim.minX, chim.maxZ, chim.minX, chim.minZ)

  // Front parapet trim (visual box in scene.ts at z=1.35): guard the roof's
  // front edge from roof level so players do not stroll off over the Lane.
  colliders.push({ ax: -5.5, az: 1.35, bx: 5.5, bz: 1.35, r: 0.16, yMin: chimYMin })

  // Rooftop chest: Theo's lookout cache in the back-west corner.
  const chestPos = new THREE.Vector3(-3.9, ROOF_TOP_Y, 19.3)
  const chest = new THREE.Group()
  chest.position.copy(chestPos)
  chest.rotation.y = Math.PI * 0.15
  const chestWood = mat(0x5a3d28, 0.9)
  const gold = mat(0xd8b98a, 0.35, 0.7)
  const cbody = new THREE.Mesh(UNIT_BOX, chestWood)
  cbody.scale.set(1.05, 0.55, 0.7)
  cbody.position.y = 0.28
  cbody.castShadow = true
  const clid = new THREE.Mesh(UNIT_BOX, chestWood)
  clid.scale.set(1.1, 0.16, 0.74)
  clid.position.y = 0.62
  clid.castShadow = true
  const cband = new THREE.Mesh(UNIT_BOX, gold)
  cband.scale.set(0.16, 0.58, 0.74)
  cband.position.y = 0.3
  const clasp = new THREE.Mesh(UNIT_BOX, gold)
  clasp.scale.set(0.2, 0.22, 0.06)
  clasp.position.set(0, 0.52, 0.38)
  chest.add(cbody, clid, cband, clasp)
  group.add(chest)

  // Hand-painted signboard by the eaves landing where the climb tops out.
  const sign = new THREE.Mesh(
    new THREE.PlaneGeometry(2.4, 0.75),
    new THREE.MeshStandardMaterial({
      map: signTexture("THEO'S LOOKOUT", 'mind the ledge'),
      emissive: 0xd8b98a, emissiveIntensity: 0.25, roughness: 0.6,
    }),
  )
  sign.position.set(4.6, ROOF_TOP_Y + 1.15, 2.6)
  sign.rotation.y = Math.PI / 2
  group.add(sign)
  pbox(group, 4.6, ROOF_TOP_Y + 0.55, 2.6, 0.12, 1.1, 0.12, woodDark)

  return { platforms: PLATFORM_BOXES, rooftopChest: new THREE.Vector3(chestPos.x, ROOF_TOP_Y + 0.4, chestPos.z) }
}
