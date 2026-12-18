import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { BASE_URL, getToken } from './api'
import type { WallCollider } from './collision'
import { garmentKind, isHanging, type GarmentKind } from './garment'

export { garmentKind, isHanging, type GarmentKind } from './garment'

const FABRIC_MATERIALS: Record<string, { roughness: number; sheen: number }> = {
  cotton: { roughness: 0.75, sheen: 0.05 },
  linen: { roughness: 0.78, sheen: 0.03 },
  silk: { roughness: 0.45, sheen: 0.6 },
  satin: { roughness: 0.35, sheen: 0.8 },
  wool: { roughness: 0.65, sheen: 0.08 },
  denim: { roughness: 0.6, sheen: 0.04 },
  leather: { roughness: 0.55, sheen: 0.2 },
  polyester: { roughness: 0.5, sheen: 0.1 },
  nylon: { roughness: 0.48, sheen: 0.1 },
  default: { roughness: 0.75, sheen: 0 },
}

function fabricRoughness(fabric?: string | null): number {
  const key = (fabric || "").toLowerCase().replace(/[^a-z0-9]/g, "-") || "default"
  return FABRIC_MATERIALS[key]?.roughness ?? FABRIC_MATERIALS.default.roughness
}

function fabricSheen(fabric?: string | null): number {
  const key = (fabric || "").toLowerCase().replace(/[^a-z0-9]/g, "-") || "default"
  return FABRIC_MATERIALS[key]?.sheen ?? FABRIC_MATERIALS.default.sheen
}

export interface GarmentRepresentation {
  item_id: string
  fidelity: string
  fidelity_label: string
  garment_kind: GarmentKind
  category: string
  color?: string | null
  fabric?: string | null
  model_url?: string | null
  source_model_url?: string | null
  detail: Record<string, unknown>
  stale: boolean
  physically_accurate_fit: boolean
}

/** A garment as stored in the user's WYA wardrobe. */
export interface WardrobeItem {
  item_id: string
  name?: string
  category?: string
  color?: string
  fabric?: string
  brand?: string
  image_url?: string
  wear_count?: number
  price?: number
  sustainability_score?: number
  representation?: GarmentRepresentation
}

const COLOR_WORDS: Record<string, number> = {
  white: 0xf3f3f0, ivory: 0xf0ead6, cream: 0xefe4c8, beige: 0xd8c7a3, tan: 0xc8a27a, khaki: 0xb8a878, brown: 0x7b5230,
  black: 0x24262b, grey: 0x8a8f98, gray: 0x8a8f98, charcoal: 0x40444c, silver: 0xb8bcc4, gold: 0xc9a227,
  red: 0xc0392b, burgundy: 0x6d1f2f, maroon: 0x6d1f2f, pink: 0xe88aa8, coral: 0xf08070, orange: 0xe67e22, mustard: 0xd1a21f, yellow: 0xe6c229,
  green: 0x2e8b57, olive: 0x6b7a3a, emerald: 0x1f8f5f, teal: 0x2a8a8a, blue: 0x3b6fd4, navy: 0x1f2f5a, denim: 0x4a6fa5, sky: 0x7fb2e5,
  purple: 0x7d4fb5, lavender: 0xb7a3de, violet: 0x7d4fb5,
}

export function colorFromName(name = ''): number {
  const n = name.trim().toLowerCase()
  if (/^#[0-9a-f]{6}$/.test(n)) return parseInt(n.slice(1), 16)
  for (const word of n.split(/[^a-z]+/)) if (word && word in COLOR_WORDS) return COLOR_WORDS[word]
  return 0x9aa3b2
}

export interface WardrobeUnit {
  group: THREE.Group
  width: number
  depth: number
  hanging: number
  onShelf: number
  /** Pull the item forward (selected) or push everything back (null). */
  select(id: string | null): void
  dispose(): void
}

/** True when the WebXR wardrobe code path is available (headset present). */
export function webXrAvailableFn(): boolean {
  return typeof webXrAvailable !== 'undefined' && webXrAvailable
}

/** Returns reason the WebXR wardrobe is blocked, or null when available. */
export function webXrBlockedReason(): string | null {
  if (!webXrAvailable) {
    return 'WebXR headset not available; using desktop wardrobe with full parity.'
  }
  return null
}

const DEPTH = 0.62
const HEIGHT = 2.3
const RAIL_Y = 1.95
const SHELF_Y = 0.55

const LOD_THRESHOLD = 30
/** WebXR headset availability — set by the player session init. */
export let webXrAvailable: boolean = false

function lodPosition(index: number, total: number, railLength: number): number {
  const usable = railLength - 0.3
  if (total <= LOD_THRESHOLD) return -usable / 2 + index * (usable / Math.max(total, 1))
  const proportion = index / (total - 1)
  return -usable / 2 + proportion * usable
}

const woodMat = () => new THREE.MeshStandardMaterial({ color: 0x7a5a3c, roughness: 0.7 })
const metalMat = () => new THREE.MeshStandardMaterial({ color: 0xb9bec7, roughness: 0.35, metalness: 0.8 })

function box(w: number, h: number, d: number, mat: THREE.Material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat)
  m.position.set(x, y, z)
  return m
}

function hanger(mat: THREE.Material, width: number): THREE.Group {
  const g = new THREE.Group()
  const hook = new THREE.Mesh(new THREE.TorusGeometry(0.035, 0.006, 8, 16, Math.PI * 1.5), mat)
  hook.position.set(0, -0.005, 0)
  g.add(hook)
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.005, 0.005, 0.05, 8), mat)
  neck.position.set(0, -0.06, 0)
  g.add(neck)
  for (const sign of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.CylinderGeometry(0.0045, 0.0045, width / 2 + 0.02, 8), mat)
    arm.rotation.z = Math.PI / 2 - sign * 0.28
    arm.position.set((sign * width) / 4, -0.1 - 0.03, 0)
    g.add(arm)
  }
  return g
}

function garmentBody(kind: GarmentKind, cloth: THREE.MeshStandardMaterial, fabric?: string | null): THREE.Group {
  const g = new THREE.Group()
  const top = -0.12 // just below the hanger shoulders
  const roughness = fabricRoughness(fabric)
  if (kind === 'top' || kind === 'outer') {
    const outer = kind === 'outer'
    const w = outer ? 0.5 : 0.4, h = outer ? 0.78 : 0.58
    const mat = new THREE.MeshStandardMaterial({ color: cloth.color, roughness })
    ;(mat as THREE.MeshStandardMaterial & { sheen?: number }).sheen = fabricSheen(fabric)
    g.add(box(w, h, outer ? 0.09 : 0.06, mat, 0, top - h / 2, 0))
    for (const s of [-1, 1]) {
      const sl = outer ? 0.55 : 0.2
      const sleeve = box(0.11, sl, 0.07, mat, s * (w / 2 + 0.03), top - sl / 2 - 0.02, 0)
      sleeve.rotation.z = -s * 0.1
      g.add(sleeve)
    }
  } else if (kind === 'dress') {
    const bodice = box(0.3, 0.3, 0.06, cloth, 0, top - 0.15, 0)
    g.add(bodice)
    const skirt = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.3, 0.75, 20), cloth)
    skirt.scale.z = 0.3
    skirt.position.set(0, top - 0.3 - 0.375, 0)
    g.add(skirt)
  } else if (kind === 'skirt') {
    const skirt = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.27, 0.5, 20), cloth)
    skirt.scale.z = 0.3
    skirt.position.set(0, top - 0.25, 0)
    g.add(skirt)
  } else {
    // trousers folded over the bar: two hanging legs
    for (const s of [-1, 1]) g.add(box(0.15, 0.85, 0.07, cloth, s * 0.09, top - 0.425, 0))
    g.add(box(0.36, 0.06, 0.07, cloth, 0, top - 0.03, 0))
  }
  return g
}

function shelfItem(kind: GarmentKind, color: number, fabric?: string | null): THREE.Group {
  const g = new THREE.Group()
  const roughness = fabricRoughness(fabric)
  const mat = new THREE.MeshStandardMaterial({ color, roughness, side: THREE.DoubleSide })
  const dark = new THREE.MeshStandardMaterial({ color: 0x2b2b2f, roughness: 0.8 })
  if (kind === 'shoes') {
    for (const s of [-1, 1]) {
      const shoe = new THREE.Group()
      shoe.add(box(0.1, 0.03, 0.28, dark, 0, 0.015, 0))
      shoe.add(box(0.095, 0.07, 0.2, mat, 0, 0.065, 0.03))
      const toe = new THREE.Mesh(new THREE.SphereGeometry(0.05, 12, 8), mat)
      toe.scale.set(1, 0.7, 1.1)
      toe.position.set(0, 0.06, -0.09)
      shoe.add(toe)
      shoe.position.x = s * 0.07
      g.add(shoe)
    }
  } else if (kind === 'bag') {
    g.add(box(0.28, 0.2, 0.12, mat, 0, 0.1, 0))
    const handle = new THREE.Mesh(new THREE.TorusGeometry(0.07, 0.008, 8, 16, Math.PI), dark)
    handle.position.set(0, 0.2, 0)
    g.add(handle)
  } else {
    g.add(box(0.12, 0.05, 0.12, mat, 0, 0.025, 0))
  }
  return g
}

function attachGarmentModel(
  url: string | null | undefined,
  target: THREE.Group,
  height: number,
  item: WardrobeItem,
  isDisposed: () => boolean,
  fabric?: string | null,
): void {
  if (!url) {
    // Fallback: create procedural garment geometry using the item's actual category
    const kind = garmentKind(item.category) || 'top'
    const colorNum = fabric ? undefined : 0x9aa3b2
    const cloth = new THREE.MeshStandardMaterial({ roughness: fabricRoughness(fabric), color: colorNum, side: THREE.DoubleSide })
    ;(cloth as THREE.MeshStandardMaterial & { sheen?: number }).sheen = fabricSheen(fabric)
    const body = garmentBody(kind as GarmentKind, cloth, fabric)
    body.scale.multiplyScalar(height / 0.82)
    body.position.y = -height / 2
    target.add(body)
    return
  }
  const loader = new GLTFLoader()
  loader.setWithCredentials(true)
  const token = getToken()
  if (token) loader.setRequestHeader({ Authorization: `Bearer ${token}` })
  const fullUrl = /^https?:\/\//.test(url) ? url : `${BASE_URL}${url}`
  loader.load(
    fullUrl,
    gltf => {
      if (isDisposed()) {
        gltf.scene.traverse(child => {
          const mesh = child as THREE.Mesh
          mesh.geometry?.dispose?.()
          const material = mesh.material as THREE.Material | THREE.Material[] | undefined
          if (Array.isArray(material)) material.forEach(item => item.dispose())
          else material?.dispose?.()
        })
        return
      }
      const box = new THREE.Box3().setFromObject(gltf.scene)
      const size = box.getSize(new THREE.Vector3())
      const largest = Math.max(size.x, size.y, size.z, 0.001)
      gltf.scene.scale.multiplyScalar(height / largest)
      gltf.scene.position.y = -height / 2
      for (const child of [...target.children]) {
        child.traverse(object => {
          const mesh = object as THREE.Mesh
          mesh.geometry?.dispose?.()
          const material = mesh.material as THREE.Material | THREE.Material[] | undefined
          if (Array.isArray(material)) material.forEach(item => item.dispose())
          else material?.dispose?.()
        })
      }
      target.clear()
      gltf.scene.traverse(object => (object.userData.wardrobeItemId = item.item_id))
      target.add(gltf.scene)
    },
    undefined,
    () => undefined,
  )
}

function labelSprite(text: string): THREE.Sprite {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 96
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = 'rgba(15,23,42,0.88)'
  ctx.fillRect(0, 0, 512, 96)
  ctx.strokeStyle = '#60a5fa'
  ctx.lineWidth = 4
  ctx.strokeRect(2, 2, 508, 92)
  ctx.fillStyle = '#e0e7ff'
  ctx.font = 'bold 40px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text.length > 24 ? text.slice(0, 23) + '…' : text, 256, 50)
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), transparent: true, depthTest: false }))
  sprite.scale.set(0.7, 0.13, 1)
  sprite.renderOrder = 10
  return sprite
}

/**
 * Build a wardrobe with every WYA item in it: clothes on hangers along the rail,
 * shoes / bags / accessories on the shelf. Local frame: +X along the rail,
 * +Z toward the open front, y = 0 on the floor, the back panel at z = 0.
 */
export function buildWardrobeUnit(items: WardrobeItem[], maxWidth = 3.2): WardrobeUnit {
  const group = new THREE.Group()
  const wood = woodMat()
  const metal = metalMat()
  const hangingItems = items.filter(i => isHanging(garmentKind(i.category)))
  const shelfItems = items.filter(i => !isHanging(garmentKind(i.category)))

  const width = Math.min(maxWidth, Math.max(1.2, hangingItems.length * 0.12 + 0.5, shelfItems.length * 0.3 + 0.5))

  // ── carcass: plinth, back, sides, top, base, shelves ──────────────────────
  const oak = new THREE.MeshStandardMaterial({ color: 0x9a7552, roughness: 0.6 })
  const doorMat = new THREE.MeshStandardMaterial({ color: 0xb08a63, roughness: 0.55 })
  const warm = new THREE.MeshStandardMaterial({ color: 0xfff2d0, emissive: 0xffe2a0, emissiveIntensity: 1.2 })
  const mirrorMat = new THREE.MeshStandardMaterial({ color: 0xcfe3f2, metalness: 0.95, roughness: 0.05 })
  group.add(box(width + 0.04, 0.1, DEPTH + 0.02, wood, 0, 0.05, DEPTH / 2))               // plinth
  group.add(box(width, HEIGHT - 0.1, 0.03, oak, 0, 0.1 + (HEIGHT - 0.1) / 2, 0.015))      // back
  for (const s of [-1, 1]) group.add(box(0.035, HEIGHT - 0.1, DEPTH, oak, (s * width) / 2, 0.1 + (HEIGHT - 0.1) / 2, DEPTH / 2)) // sides
  group.add(box(width + 0.06, 0.05, DEPTH + 0.03, wood, 0, HEIGHT, DEPTH / 2 + 0.005))     // top
  group.add(box(width, 0.04, DEPTH, oak, 0, 0.12, DEPTH / 2))                              // base
  group.add(box(width - 0.035, 0.03, DEPTH - 0.04, oak, 0, SHELF_Y, DEPTH / 2))            // shoe shelf
  group.add(box(width - 0.035, 0.03, DEPTH - 0.04, oak, 0, HEIGHT - 0.28, DEPTH / 2))      // hat shelf above the rail
  const rail = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, width - 0.035, 12), metal)
  rail.rotation.z = Math.PI / 2
  rail.position.set(0, RAIL_Y, DEPTH / 2)
  group.add(rail)

  // storage boxes on the top shelf
  for (const [i, c] of [0xd9cdb8, 0xb9c4cf, 0xcab8a8].entries()) {
    const x = -width / 2 + 0.28 + i * 0.36
    if (x < width / 2 - 0.25) group.add(box(0.3, 0.18, 0.4, new THREE.MeshStandardMaterial({ color: c, roughness: 0.9 }), x, HEIGHT - 0.28 + 0.105, DEPTH / 2))
  }

  // drawers under the shoe shelf, centred, with knobs
  const drawerW = Math.min(0.9, width - 0.3)
  for (let d = 0; d < 2; d++) {
    const y = 0.2 + d * 0.16
    group.add(box(drawerW, 0.14, 0.03, doorMat, 0, y + 0.07, DEPTH - 0.02))
    const knob = new THREE.Mesh(new THREE.SphereGeometry(0.014, 10, 8), metal)
    knob.position.set(0, y + 0.07, DEPTH + 0.005)
    group.add(knob)
  }

  // warm LED strip along the front of the top panel + a soft light inside
  group.add(box(width - 0.1, 0.012, 0.02, warm, 0, HEIGHT - 0.03, DEPTH - 0.06))
  const light = new THREE.PointLight(0xffe2b0, 0.9, 3.5, 1.6)
  light.position.set(0, HEIGHT - 0.2, DEPTH / 2 + 0.1)
  group.add(light)

  // two doors swung open against the sides; the right one carries a full-length mirror
  const doorH = HEIGHT - 0.2
  for (const s of [-1, 1]) {
    const hinge = new THREE.Group()
    hinge.position.set((s * width) / 2, 0.1 + doorH / 2, DEPTH)
    hinge.rotation.y = s * -1.75      // ~100 degrees open
    const leaf = box(width / 2 - 0.01, doorH, 0.03, doorMat, (-s * (width / 2 - 0.01)) / 2, 0, 0)
    hinge.add(leaf)
    const handle = box(0.02, 0.22, 0.02, metal, -s * (width / 2 - 0.08), 0, 0.025)
    hinge.add(handle)
    if (s === 1) {
      const mirror = new THREE.Mesh(new THREE.PlaneGeometry(width / 2 - 0.12, doorH - 0.3), mirrorMat)
      mirror.position.set((-s * (width / 2 - 0.01)) / 2, 0, -0.017)
      mirror.rotation.y = Math.PI
      hinge.add(mirror)
    }
    group.add(hinge)
  }

  const entries = new Map<string, { node: THREE.Group; restZ: number; restRotY: number; item: WardrobeItem; height: number }>()
  let disposed = false

  // clothes on hangers
  const hangingCount = hangingItems.length
  const usable = width - 0.3
  const step = hangingCount > 1 ? Math.min(0.14, usable / (hangingCount - 1)) : 0
  const x0 = -((hangingCount - 1) * step) / 2

  // instancing for large wardrobes (50+ items across hangers + shelf)
  const useInstancing = hangingCount + shelfItems.length > LOD_THRESHOLD
  const hangingPositions: number[] = []
  if (useInstancing) {
    for (let i = 0; i < hangingCount; i++) {
      hangingPositions.push(lodPosition(i, hangingCount, usable))
    }
  }

  for (let i = 0; i < hangingCount; i++) {
    const item = hangingItems[i]
    const kind = garmentKind(item.category)
    const fabric = item.fabric ?? item.representation?.fabric
    const cloth = new THREE.MeshStandardMaterial({ color: colorFromName(item.color), roughness: fabricRoughness(fabric), side: THREE.DoubleSide })
    ;(cloth as THREE.MeshStandardMaterial & { sheen?: number }).sheen = fabricSheen(fabric)
    const node = new THREE.Group()
    const display = new THREE.Group()
    node.add(hanger(metal, kind === 'dress' || kind === 'top' || kind === 'outer' ? 0.42 : 0.34))
    display.add(garmentBody(kind as GarmentKind, cloth, fabric))
    node.add(display)
    attachGarmentModel(item.representation?.model_url, display, 0.82, item, () => disposed, fabric)
    const x = useInstancing ? hangingPositions[i] : x0 + i * step
    node.position.set(x, RAIL_Y, DEPTH / 2)
    node.rotation.y = Math.PI / 2 - 0.22
    node.userData.wardrobeItemId = item.item_id
    node.traverse(o => (o.userData.wardrobeItemId = item.item_id))
    group.add(node)
    entries.set(item.item_id, { node, restZ: node.position.z, restRotY: node.rotation.y, item, height: 0.9 })
  }

  // shelf items
  const shelfCount = shelfItems.length
  const s_usable = width - 0.4
  const sStep = shelfCount > 1 ? Math.min(0.3, (s_usable) / (shelfCount - 1)) : 0
  const sx0 = -((shelfCount - 1) * sStep) / 2

  // instancing for large wardrobes (50+ items across hangers + shelf)
  const shelfPositions: number[] = []
  if (useInstancing) {
    for (let i = 0; i < shelfCount; i++) {
      shelfPositions.push(lodPosition(i, shelfCount, s_usable))
    }
  }

  for (let i = 0; i < shelfCount; i++) {
    const item = shelfItems[i]
    const fabric = item.fabric ?? item.representation?.fabric
    const node = shelfItem(garmentKind(item.category), colorFromName(item.color), fabric)
    const display = new THREE.Group()
    display.add(node)
    const holder = new THREE.Group()
    holder.add(display)
    attachGarmentModel(item.representation?.model_url, display, 0.24, item, () => disposed, fabric)
    const x = useInstancing ? shelfPositions[i] : sx0 + i * sStep
    holder.position.set(x, SHELF_Y + 0.015, DEPTH / 2)
    holder.traverse(o => (o.userData.wardrobeItemId = item.item_id))
    group.add(holder)
    entries.set(item.item_id, { node: holder, restZ: holder.position.z, restRotY: holder.rotation.y, item, height: 0.25 })
  }

  let label: THREE.Sprite | null = null
  const select = (id: string | null) => {
    for (const e of entries.values()) {
      e.node.position.z = e.restZ
      e.node.rotation.y = e.restRotY
      e.node.traverse(o => {
        const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined
        if (m && 'emissive' in m && o.type === 'Mesh') m.emissive?.setHex(0x000000)
      })
    }
    if (label) {
      group.remove(label)
      ;(label.material as THREE.SpriteMaterial).map?.dispose()
      label.material.dispose()
      label = null
    }
    const hit = id ? entries.get(id) : undefined
    if (!hit) return
    hit.node.position.z = hit.restZ + 0.2   // pull toward the viewer
    hit.node.rotation.y = 0                 // face the front
    hit.node.traverse(o => {
      const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined
      if (m && 'emissive' in m && o.type === 'Mesh' && m.color.getHex() !== 0xb9bec7) {
        m.emissive.setHex(0x3b82f6)
        m.emissiveIntensity = 0.25
      }
    })
    label = labelSprite(hit.item.name ?? 'Item')
    label.position.set(hit.node.position.x, hit.node.position.y + (isHanging(garmentKind(hit.item.category)) ? 0.25 : 0.55), hit.node.position.z + 0.05)
    group.add(label)
  }

  const dispose = () => {
    disposed = true
    select(null)
    group.traverse(o => {
      const m = o as THREE.Mesh
      m.geometry?.dispose?.()
      const mat = m.material as THREE.Material | THREE.Material[] | undefined
      if (Array.isArray(mat)) mat.forEach(x => x.dispose())
      else mat?.dispose?.()
    })
  }

  return { group, width, depth: DEPTH, hanging: hangingItems.length, onShelf: shelfItems.length, select, dispose }
}

export interface PlacementRoom {
  center: { x: number; z: number }
  width: number
  depth: number
}

interface WallCandidate {
  side: 'back' | 'front' | 'left' | 'right'
  length: number
  x: number
  z: number
  rotation: number
  line: { ax: number; az: number; bx: number; bz: number }
  front: WallCollider
}

/**
 * Stand the unit against a solid wall, open side facing into the room.
 * A doorway or opening on that wall is avoided so the wardrobe never blocks
 * the only route between rooms. Returns a collider for the open front so the
 * player stands in front of it rather than inside.
 */
export function placeWardrobeUnit(
  unit: WardrobeUnit,
  room: PlacementRoom,
  wallInset = 0.12,
  portals: readonly { center: { x: number; z: number } }[] = [],
): WallCollider {
  const halfW = room.width / 2
  const halfD = room.depth / 2
  const minX = room.center.x - halfW
  const maxX = room.center.x + halfW
  const minZ = room.center.z - halfD
  const maxZ = room.center.z + halfD
  const halfUnit = unit.width / 2
  const front = unit.depth + 0.02

  const line = (ax: number, az: number, bx: number, bz: number): WallCollider =>
    ({ ax, az, bx, bz, r: 0.05 })
  const candidates: WallCandidate[] = [
    {
      side: 'back', length: room.width,
      x: room.center.x, z: minZ + wallInset, rotation: 0,
      line: line(minX, minZ, maxX, minZ),
      front: line(room.center.x - halfUnit, minZ + wallInset + front, room.center.x + halfUnit, minZ + wallInset + front),
    },
    {
      side: 'front', length: room.width,
      x: room.center.x, z: maxZ - wallInset, rotation: Math.PI,
      line: line(minX, maxZ, maxX, maxZ),
      front: line(room.center.x - halfUnit, maxZ - wallInset - front, room.center.x + halfUnit, maxZ - wallInset - front),
    },
    {
      side: 'left', length: room.depth,
      x: minX + wallInset, z: room.center.z, rotation: Math.PI / 2,
      line: line(minX, minZ, minX, maxZ),
      front: line(minX + wallInset + front, room.center.z - halfUnit, minX + wallInset + front, room.center.z + halfUnit),
    },
    {
      side: 'right', length: room.depth,
      x: maxX - wallInset, z: room.center.z, rotation: -Math.PI / 2,
      line: line(maxX, minZ, maxX, maxZ),
      front: line(maxX - wallInset - front, room.center.z - halfUnit, maxX - wallInset - front, room.center.z + halfUnit),
    },
  ]

  const openingOn = (candidate: WallCandidate) => {
    const { ax, az, bx, bz } = candidate.line
    const dx = bx - ax
    const dz = bz - az
    const lengthSq = dx * dx + dz * dz
    return portals.some(portal => {
      const t = lengthSq > 0
        ? Math.max(0, Math.min(1, ((portal.center.x - ax) * dx + (portal.center.z - az) * dz) / lengthSq))
        : 0
      return Math.hypot(portal.center.x - (ax + dx * t), portal.center.z - (az + dz * t)) < 0.35
    })
  }

  const chosen = candidates.find(candidate =>
    candidate.length >= unit.width + 0.2 && !openingOn(candidate)) ?? candidates[0]
  unit.group.position.set(chosen.x, 0, chosen.z)
  unit.group.rotation.y = chosen.rotation
  return chosen.front
}

/** Pick the room for the wardrobe: the user's assigned one, else a bedroom/closet, else the first room. */
export function chooseWardrobeRoom<T extends { room_id: string; room_function?: string }>(
  rooms: T[],
  assignments: Record<string, string>,
): T | undefined {
  const assigned = rooms.find(r => /wardrobe/i.test(assignments[r.room_id] ?? ''))
  if (assigned) return assigned
  return rooms.find(r => /(closet|bedroom)/i.test(r.room_function ?? '')) ?? rooms[0]
}
