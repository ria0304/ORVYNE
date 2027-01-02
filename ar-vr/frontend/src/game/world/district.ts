import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'
import type { WallCollider } from '../../lib/collision'
import { getVenueBlueprint } from '../../lib/venues3d'
import { DESTINATION_CATEGORIES } from '../../lib/worldDestinations'
import {
  DESTINATION_SITES, DOOR_GAP, FACADE_HEIGHT, FACADE_WIDTH, LOBBY_DEPTH,
  type DestinationSite, type Outward, type Vec2,
} from './destinations'

/**
 * The city district beyond the Lane (Priority 1): East/West Avenues, North
 * Avenue, the two connector streets from the Lane, Studio Green plaza, and a
 * street facade + walk-in lobby for every one of the 24 destinations.
 *
 * Facades are permanent, cheap shared-geometry buildings (one THREE.Group
 * per site so WorldCanvas can LOD-cull far groups); the destination INTERIOR
 * behind each door is streamed by WorldCanvas into the site's far cell (see
 * destinations.ts). Backdrop buildings fill the remaining frontage so the
 * streets read as a continuous city rather than isolated portals. Every
 * building pushes full-perimeter colliders with the door gap open, so the
 * whole district is walkable/drivable with no through-building shortcuts.
 */

export interface DistrictSeat {
  id: string
  label: string
  x: number
  z: number
  yaw: number
  surfaceY: number
}

export interface DistrictResult {
  group: THREE.Group
  /** Per-destination facade groups keyed by destination id (for LOD visibility). */
  siteGroups: Map<string, THREE.Group>
  /** Portal plane per destination, hidden while that room is physically active. */
  portals: Map<string, THREE.Mesh>
  /** Backdrop-building groups with their centre, for the facade LOD cull. */
  backdropCulls: { group: THREE.Group; x: number; z: number }[]
  /** Sign mesh per destination (texture swapped by distance LOD, R2 A2). */
  signs: Map<string, THREE.Mesh>
  seats: DistrictSeat[]
}

const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1)
/** Shared per-facade geometries (R2 A2): identical sizes for all 24 sites,
 *  so one geometry each instead of 24 uploads. */
const UNIT_SPHERE = new THREE.SphereGeometry(1, 12, 9)
const SIGN_PLANE = new THREE.PlaneGeometry(6.6, 1.05)
const PORTAL_PLANE = new THREE.PlaneGeometry(DOOR_GAP + 0.5, 3.0)
const BULB_SPHERE = new THREE.SphereGeometry(0.17, 12, 10)
const TREE_TRUNK = new THREE.CylinderGeometry(0.13, 0.26, 2.7, 7)

const mat = (color: number, roughness = 0.85, metalness = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness })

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

/** Deterministic 0..1 hash (same family as neighbourhood.ts). */
function hash(n: number): number {
  let x = (Math.floor(n) + 1) * 2654435761
  x = (x ^ (x >>> 15)) >>> 0
  x = (x * 2246822519) >>> 0
  x = (x ^ (x >>> 13)) >>> 0
  return x / 4294967296
}

function signTexture(title: string, sub: string): THREE.Texture {
  if (typeof document === 'undefined') {
    const tex = new THREE.DataTexture(new Uint8Array([36, 29, 22, 255]), 1, 1)
    tex.needsUpdate = true
    return tex
  }
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 112
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#17131f'
  ctx.fillRect(0, 0, 512, 112)
  ctx.strokeStyle = '#c9a24a'
  ctx.lineWidth = 4
  ctx.strokeRect(8, 8, 496, 96)
  ctx.fillStyle = '#f4dfb8'
  ctx.textAlign = 'center'
  let font = 44
  ctx.font = `600 ${font}px Georgia, serif`
  while (ctx.measureText(title).width > 470 && font > 18) {
    font -= 2
    ctx.font = `600 ${font}px Georgia, serif`
  }
  ctx.fillText(title, 256, sub ? 52 : 68)
  if (sub) {
    ctx.fillStyle = 'rgba(216,185,138,0.75)'
    ctx.font = '500 19px Inter, sans-serif'
    ctx.fillText(sub.toUpperCase(), 256, 88)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

/** Local frame for a facade: `u` runs along the frontage, `v` points INTO the building. */
interface Frame { u: Vec2; v: Vec2; outward: Outward }

function frameFor(outward: Outward): Frame {
  const v = { x: -outward.x, z: -outward.z }
  // u = v rotated -90° about Y in XZ: (x,z) -> (v.z, -v.x) keeps a right-handed street frame.
  const u = { x: v.z, z: -v.x }
  return { u, v, outward }
}

function at(frame: Frame, entrance: Vec2, along: number, depth: number): Vec2 {
  return {
    x: entrance.x + frame.u.x * along + frame.v.x * depth,
    z: entrance.z + frame.u.z * along + frame.v.z * depth,
  }
}

/** Box aligned to a facade frame (width along `u`, depth along `v`), world-centred. */
function frameBox(
  group: THREE.Group,
  frame: Frame,
  entrance: Vec2,
  along: number,
  depth: number,
  widthU: number,
  height: number,
  depthV: number,
  material: THREE.Material,
  y = height / 2,
) {
  const centre = at(frame, entrance, along, depth)
  const ry = Math.atan2(frame.u.x, frame.u.z) + Math.PI / 2
  const mesh = box(widthU, height, depthV, material, centre.x, y, centre.z, ry)
  group.add(mesh)
  return mesh
}

function perimeterColliders(
  colliders: WallCollider[],
  frame: Frame,
  entrance: Vec2,
  halfWidth: number,
  depth: number,
  doorGapHalf = 0,
  openBack = false,
) {
  const c = (along: number, d: number) => at(frame, entrance, along, d)
  const frontA = c(-halfWidth, 0)
  const frontB = c(-doorGapHalf, 0)
  const frontC = c(halfWidth, 0)
  const backA = c(-halfWidth, depth)
  const backB = c(halfWidth, depth)
  seg(colliders, frontA.x, frontA.z, frontB.x, frontB.z)
  if (doorGapHalf > 0) seg(colliders, c(doorGapHalf, 0).x, c(doorGapHalf, 0).z, frontC.x, frontC.z)
  else seg(colliders, frontB.x, frontB.z, frontC.x, frontC.z)
  if (!openBack) seg(colliders, backA.x, backA.z, backB.x, backB.z)
  seg(colliders, frontA.x, frontA.z, backA.x, backA.z)
  seg(colliders, frontC.x, frontC.z, backB.x, backB.z)
}

const DARK_GLASS = mat(0x141e28, 0.25, 0.4)
/** Untextured sign face used beyond the sign-detail range (R2 A2): stops
 *  distant facade sign canvases from uploading GPU textures. */
const SIGN_PLAIN_MAT = new THREE.MeshStandardMaterial({
  color: 0x2a2118, emissive: 0xd8b98a, emissiveIntensity: 0.18, roughness: 0.6,
})
const TRIM = mat(0x8a6f4d, 0.6, 0.3)

export function buildFacade(
  site: DestinationSite,
  colliders: WallCollider[],
  litWindowMaterial: THREE.Material,
  seed: number,
): THREE.Group {
  const group = new THREE.Group()
  group.name = `destination-facade:${site.destinationId}`
  const frame = frameFor(site.outward)
  const blueprint = getVenueBlueprint(site.destinationId)
  const wallMat = mat(blueprint?.palette.wall ?? 0x4a4356, 0.9)
  const accentMat = mat(blueprint?.palette.accent ?? 0xb08d57, 0.6, 0.3)
  const W = FACADE_WIDTH
  const D = LOBBY_DEPTH
  const H = FACADE_HEIGHT
  const gap = DOOR_GAP / 2

  // Front wall: two segments flanking the door gap + lintel above it.
  // The five structural walls are tagged `mainWall`: only they cast shadows
  // (R2 A2 — trim/glass/signs rendered into the shadow pass doubled calls).
  const segW = (W / 2 - gap)
  // R2 A2: same-material parts are merged into one mesh per facade at the
  // end of this builder (walls 5→1, trim/glass likewise), cutting both
  // main-pass and shadow-pass calls for all 24 sites.
  const wallParts: THREE.Mesh[] = []
  const trimParts: THREE.Mesh[] = []
  const accentParts: THREE.Mesh[] = []
  const litGlassParts: THREE.Mesh[] = []
  const darkGlassParts: THREE.Mesh[] = []
  wallParts.push(frameBox(group, frame, site.entrance, -(gap + segW / 2), 0, segW, H, 0.24, wallMat))
  wallParts.push(frameBox(group, frame, site.entrance, gap + segW / 2, 0, segW, H, 0.24, wallMat))
  wallParts.push(frameBox(group, frame, site.entrance, 0, 0, DOOR_GAP, H - 3.1, 0.24, wallMat, 3.1 + (H - 3.1) / 2))
  // Side walls, roof and lobby floor. The back wall is deliberately absent:
  // the streamed venue's own front wall (with its entrance gap) becomes the
  // back of the lobby, so walking through is physically continuous.
  wallParts.push(frameBox(group, frame, site.entrance, -W / 2, D / 2, 0.24, H, D, wallMat))
  wallParts.push(frameBox(group, frame, site.entrance, W / 2, D / 2, 0.24, H, D, wallMat))
  const roof = frameBox(group, frame, site.entrance, 0, D / 2, W + 0.5, 0.28, D + 0.5, mat(0x2e2a38, 0.9), H + 0.14)
  roof.castShadow = false
  frameBox(group, frame, site.entrance, 0, D / 2, W, 0.08, D, mat(0x54402f, 1), 0.02)
  // Plinth + cornice lines.
  frameBox(group, frame, site.entrance, 0, 0, W + 0.2, 0.5, 0.34, mat(0x2b2723, 0.95), 0.25)
  trimParts.push(frameBox(group, frame, site.entrance, 0, -0.05, W + 0.2, 0.2, 0.36, TRIM, 3.15))
  // Door frame trim + step.
  accentParts.push(frameBox(group, frame, site.entrance, -gap - 0.08, -0.05, 0.18, 3.1, 0.4, accentMat, 1.55))
  accentParts.push(frameBox(group, frame, site.entrance, gap + 0.08, -0.05, 0.18, 3.1, 0.4, accentMat, 1.55))
  frameBox(group, frame, site.entrance, 0, -0.75, DOOR_GAP + 0.7, 0.09, 1.3, mat(0x8a7a63, 1), 0.045)
  // Shopfront glass flanking the door (lit or dark by hash).
  for (const sideSign of [-1, 1] as const) {
    const lit = hash(seed * 17 + (sideSign > 0 ? 5 : 11)) < 0.55
    const glass = frameBox(group, frame, site.entrance, sideSign * (gap + segW / 2), -0.14, segW - 0.7, 2.1, 0.06, lit ? litWindowMaterial : DARK_GLASS, 1.75)
    ;(lit ? litGlassParts : darkGlassParts).push(glass)
    trimParts.push(frameBox(group, frame, site.entrance, sideSign * (gap + segW / 2), -0.16, segW - 0.5, 2.3, 0.05, TRIM, 1.75))
  }
  // Sign above the door, facing the street.
  const signCentre = at(frame, site.entrance, 0, -0.28)
  const sign = new THREE.Mesh(
    SIGN_PLANE,
    new THREE.MeshStandardMaterial({
      map: signTexture(site.name, DESTINATION_CATEGORIES[site.category].label),
      emissive: 0xd8b98a, emissiveIntensity: 0.32, roughness: 0.5,
    }),
  )
  sign.position.set(signCentre.x, 3.95, signCentre.z)
  sign.rotation.y = Math.atan2(site.outward.x, site.outward.z)
  sign.name = 'facade-sign'
  sign.userData.texturedMat = sign.material
  sign.userData.plainMat = SIGN_PLAIN_MAT
  // Start plain (R2 A2): the textured canvas uploads only once the LOD loop
  // swaps it in near the player, not on frame 1 for every visible facade.
  sign.material = SIGN_PLAIN_MAT
  group.add(sign)
  // Dark portal panel at the threshold. It is hidden the moment the room is
  // active, so the player walks straight through into the venue.
  const backCentre = at(frame, site.entrance, 0, D - 0.05)
  const portal = new THREE.Mesh(
    PORTAL_PLANE,
    new THREE.MeshStandardMaterial({ color: 0x14111c, emissive: blueprint?.palette.light ?? 0xffe2b8, emissiveIntensity: 0.16, roughness: 0.9 }),
  )
  portal.position.set(backCentre.x, 1.5, backCentre.z)
  portal.rotation.y = Math.atan2(site.outward.x, site.outward.z)
  portal.userData.venuePortal = site.destinationId
  group.add(portal)
  // Warm lobby bulb (emissive only — lights stay cheap).
  const bulbCentre = at(frame, site.entrance, 0, D / 2)
  const bulb = new THREE.Mesh(
    BULB_SPHERE,
    new THREE.MeshStandardMaterial({ color: 0xffe2ae, emissive: 0xffc98a, emissiveIntensity: 1.8, roughness: 0.4 }),
  )
  bulb.position.set(bulbCentre.x, 3.0, bulbCentre.z)
  group.add(bulb)

  // Merge same-material parts (R2 A2). The merged wall mesh is tagged
  // mainWall so the shadow pass keeps exactly one caster per facade.
  const mergeParts = (parts: THREE.Mesh[], isWall: boolean) => {
    if (parts.length === 0) return
    if (parts.length === 1) {
      if (isWall) parts[0].userData.mainWall = true
      return
    }
    const geos = parts.map(part => {
      part.updateMatrix()
      const geo = part.geometry.clone()
      geo.applyMatrix4(part.matrix)
      return geo
    })
    const merged = new THREE.Mesh(mergeGeometries(geos, false), parts[0].material)
    geos.forEach(geo => geo.dispose())
    merged.receiveShadow = true
    if (isWall) merged.userData.mainWall = true
    for (const part of parts) group.remove(part)
    group.add(merged)
  }
  mergeParts(wallParts, true)
  mergeParts(trimParts, false)
  mergeParts(accentParts, false)
  mergeParts(litGlassParts, false)
  mergeParts(darkGlassParts, false)

  // Shadow pass: structural walls only.
  group.traverse(obj => {
    const mesh = obj as THREE.Mesh
    if (mesh.isMesh && !mesh.userData.mainWall) mesh.castShadow = false
  })
  perimeterColliders(colliders, frame, site.entrance, W / 2, D, gap, true)
  return group
}

/** Shared geometries/materials every facade reuses — never disposed per-facade. */
const SHARED_FACADE_GEOMETRIES = new Set<THREE.BufferGeometry>([UNIT_BOX, UNIT_SPHERE, SIGN_PLANE, PORTAL_PLANE, BULB_SPHERE, TREE_TRUNK])
const SHARED_FACADE_MATERIALS = new Set<THREE.Material>([SIGN_PLAIN_MAT, DARK_GLASS])

/**
 * Dispose a (dynamic) facade group without touching shared district assets:
 * merged clone geometries and per-facade materials (incl. the sign's
 * textured material + canvas texture) are freed; shared UNIT_BOX/SIGN_PLANE
 * geometries, SIGN_PLAIN_MAT/DARK_GLASS, and caller-owned materials survive.
 */
export function destroyFacadeGroup(group: THREE.Group, preserveMaterials: ReadonlySet<THREE.Material> = new Set()): void {
  const disposedMaterials = new Set<THREE.Material>()
  group.traverse(obj => {
    const mesh = obj as THREE.Mesh
    if (!mesh.isMesh) return
    if (!SHARED_FACADE_GEOMETRIES.has(mesh.geometry)) mesh.geometry.dispose()
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const material of materials) {
      if (!material || disposedMaterials.has(material)) continue
      if (SHARED_FACADE_MATERIALS.has(material) || preserveMaterials.has(material)) continue
      disposedMaterials.add(material)
      const withMap = material as THREE.MeshStandardMaterial
      withMap.map?.dispose()
      material.dispose()
    }
    // The sign's textured variant is only referenced from userData while the
    // plain LOD material is active — free it (and its canvas texture) too.
    const textured = mesh.userData.texturedMat as THREE.Material | undefined
    if (textured && !disposedMaterials.has(textured)) {
      disposedMaterials.add(textured)
      ;(textured as THREE.MeshStandardMaterial).map?.dispose()
      textured.dispose()
    }
  })
  group.clear()
}

interface BackdropSpec {
  centre: Vec2
  outward: Outward
  width: number
  depth: number
  height: number
  seed: number
}

/** A closed neighbouring building: solid box, windows, full perimeter colliders.
 *  One group per building (R2 A2) so WorldCanvas can LOD-cull far backdrops. */
function buildBackdrop(parent: THREE.Group, spec: BackdropSpec, colliders: WallCollider[], litWindowMaterial: THREE.Material): THREE.Group {
  const group = new THREE.Group()
  parent.add(group)
  const frame = frameFor(spec.outward)
  const entrance: Vec2 = {
    x: spec.centre.x - frame.v.x * (spec.depth / 2),
    z: spec.centre.z - frame.v.z * (spec.depth / 2),
  }
  const wallMat = mat([0x4a4356, 0x584a44, 0x3f4f46, 0x56443c, 0x434a5e][spec.seed % 5], 0.92)
  frameBox(group, frame, entrance, 0, spec.depth / 2, spec.width, spec.height, spec.depth, wallMat)
  frameBox(group, frame, entrance, 0, spec.depth / 2, spec.width + 0.4, 0.3, spec.depth + 0.4, mat(0x2c3038, 0.9), spec.height + 0.15)
  frameBox(group, frame, entrance, 0, 0, spec.width + 0.2, 0.6, 0.3, mat(0x2b2723, 0.95), 0.3)
  const bays = Math.max(1, Math.floor(spec.width / 3.2))
  for (let i = 0; i < bays; i++) {
    const along = bays === 1 ? 0 : -spec.width / 2 + (spec.width / bays) * (i + 0.5)
    for (const y of [1.9, 3.9]) {
      if (y > spec.height - 1) continue
      const lit = hash(spec.seed * 31 + i * 7 + y * 13) < 0.45
      frameBox(group, frame, entrance, along, -0.16, 1.5, 1.5, 0.06, lit ? litWindowMaterial : DARK_GLASS, y)
    }
  }
  // A closed door (visual) so no backdrop reads as a missed entrance.
  frameBox(group, frame, entrance, spec.width / 4, -0.14, 1.0, 2.3, 0.1, mat(0x1d1a20, 0.7), 1.15)
  // R2 A2: merge repeated window boxes per material (lit/dark panes).
  {
    const byMat = new Map<THREE.Material, THREE.Mesh[]>()
    for (const child of [...group.children]) {
      const mesh = child as THREE.Mesh
      if (!mesh.isMesh) continue
      const material = mesh.material as THREE.Material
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
      merged.receiveShadow = true
      for (const part of parts) group.remove(part)
      group.add(merged)
    }
  }
  // Only the solid mass + roof cap cast shadows (R2 A2 shadow-pass budget).
  group.traverse(obj => {
    const mesh = obj as THREE.Mesh
    if (mesh.isMesh) mesh.castShadow = mesh.scale.y > 3
  })
  perimeterColliders(colliders, frame, entrance, spec.width / 2, spec.depth, 0)
  return group
}

function roadPlane(group: THREE.Group, material: THREE.Material, w: number, d: number, x: number, z: number) {
  const road = new THREE.Mesh(new THREE.PlaneGeometry(w, d), material)
  road.rotation.x = -Math.PI / 2
  road.position.set(x, 0.012, z)
  road.receiveShadow = true
  group.add(road)
  return road
}

export function buildDistrict(
  scene: THREE.Object3D,
  colliders: WallCollider[],
  opts: { roadMaterial: THREE.Material; litWindowMaterial: THREE.Material },
): DistrictResult {
  const group = new THREE.Group()
  group.name = 'orvyne-district'
  scene.add(group)
  const siteGroups = new Map<string, THREE.Group>()
  const portals = new Map<string, THREE.Mesh>()
  const backdropGroup = new THREE.Group()
  backdropGroup.name = 'district-backdrop'
  group.add(backdropGroup)

  // Roads: East/West Avenues (centres x=±48, z from the south caps to North
  // Avenue), North Avenue (centre z=-84), and the two Lane connectors. The
  // avenue spacing gives every destination lot (lobby + full interior) room
  // to stand behind its facade without intersecting city geometry.
  roadPlane(group, opts.roadMaterial, 8, 104, 48, -35)
  roadPlane(group, opts.roadMaterial, 8, 104, -48, -35)
  roadPlane(group, opts.roadMaterial, 112, 8, 0, -84)
  roadPlane(group, opts.roadMaterial, 54, 8, 25, -24)
  roadPlane(group, opts.roadMaterial, 54, 8, -25, -24)
  // Avenue centre dashes: one InstancedMesh (R2 A2; was ~34 meshes).
  const dashMat = mat(0xcbb27d, 0.8)
  const dashMats: THREE.Matrix4[] = []
  const dashAt = (x: number, z: number, w: number, d: number) => {
    dashMats.push(new THREE.Matrix4().compose(
      new THREE.Vector3(x, 0.03, z), new THREE.Quaternion(), new THREE.Vector3(w, 0.02, d)))
  }
  for (const x of [48, -48]) for (let z = 12; z > -80; z -= 5) dashAt(x, z, 0.18, 1.5)
  for (let x = -52; x <= 52; x += 5) dashAt(x, -84, 1.5, 0.18)
  const dashes = new THREE.InstancedMesh(UNIT_BOX, dashMat, dashMats.length)
  dashMats.forEach((m, i) => dashes.setMatrixAt(i, m))
  dashes.instanceMatrix.needsUpdate = true
  dashes.receiveShadow = true
  group.add(dashes)

  // Avenue lamps: emissive heads everywhere, a few real lights (forward-renderer budget).
  const postMat = mat(0x2b2e37, 0.6, 0.4)
  const lampHeadMat = new THREE.MeshStandardMaterial({ color: 0xffd79b, emissive: 0xffbe78, emissiveIntensity: 1.6, roughness: 0.5 })
  let lampIndex = 0
  const lampSpots: [number, number][] = []
  for (const x of [43.4, 52.6, -43.4, -52.6]) for (let z = 10; z >= -76; z -= 12) lampSpots.push([x, z])
  for (let x = -48; x <= 48; x += 12) lampSpots.push([x, -79.4], [x, -88.6])
  // Lamp posts + heads instanced (R2 A2; was 2 meshes per lamp). The
  // surviving doorway exclusion and every-9th real light are unchanged.
  const lampSpotsKept: [number, number][] = []
  for (const [lx, lz] of lampSpots) {
    if (DESTINATION_SITES.some(site => Math.hypot(lx - site.entrance.x, lz - site.entrance.z) < 2.4)) continue
    lampSpotsKept.push([lx, lz])
    seg(colliders, lx - 0.25, lz, lx + 0.25, lz)
    if (lampIndex++ % 9 === 0) {
      const light = new THREE.PointLight(0xffc078, 4, 10, 2)
      light.position.set(lx, 5, lz)
      group.add(light)
    }
  }
  const instancedBoxes = (spots: [number, number][], y: number, sx: number, sy: number, sz: number, material: THREE.Material) => {
    const mesh = new THREE.InstancedMesh(UNIT_BOX, material, spots.length)
    spots.forEach(([lx, lz], i) => mesh.setMatrixAt(i, new THREE.Matrix4().compose(
      new THREE.Vector3(lx, y, lz), new THREE.Quaternion(), new THREE.Vector3(sx, sy, sz))))
    mesh.instanceMatrix.needsUpdate = true
    mesh.receiveShadow = true
    group.add(mesh)
  }
  instancedBoxes(lampSpotsKept, 2.5, 0.15, 5.0, 0.15, postMat)
  instancedBoxes(lampSpotsKept, 5.05, 0.7, 0.18, 0.7, lampHeadMat)

  // Destination facades (one LOD group per site).
  const signs = new Map<string, THREE.Mesh>()
  DESTINATION_SITES.forEach((site, index) => {
    const facade = buildFacade(site, colliders, opts.litWindowMaterial, index + 3)
    group.add(facade)
    siteGroups.set(site.destinationId, facade)
    const portal = facade.children.find(child => child.userData.venuePortal === site.destinationId)
    if (portal instanceof THREE.Mesh) portals.set(site.destinationId, portal)
    const sign = facade.getObjectByName('facade-sign')
    if (sign instanceof THREE.Mesh) signs.set(site.destinationId, sign)
  })

  // Backdrop buildings fill the remaining frontage.
  const backdrops: BackdropSpec[] = []
  const seed = 100
  // North Avenue's frontages are fully taken by the five cultural/venue
  // facades (10.4 m wide every 12 m), so no backdrop infill stands there —
  // a solid backdrop between facades would poke through the active venue's
  // front wall. The rest of the Studio Green frontage stays open plaza.
  // Avenue south-end caps: turning buildings closing each avenue, set back
  // (front line z=13.5) so they clear the z=2 venues' lots (width to z=12).
  backdrops.push({ centre: { x: 48, z: 16 }, outward: { x: 0, z: -1 }, width: 20, depth: 5, height: 7, seed: seed })
  backdrops.push({ centre: { x: -48, z: 16 }, outward: { x: 0, z: -1 }, width: 20, depth: 5, height: 7.5, seed: seed + 1 })
  const backdropCulls: DistrictResult['backdropCulls'] = []
  for (const spec of backdrops) {
    const g = buildBackdrop(backdropGroup, spec, colliders, opts.litWindowMaterial)
    backdropCulls.push({ group: g, x: spec.centre.x, z: spec.centre.z })
  }

  // No connector hedges: the blocks either side of the connector roads are
  // now venue lots (the z=-10/-34 interiors stand exactly where the hedges
  // were), and their own walls + facade colliders close the frontage.

  // Studio Green: lawn plaza between the connectors and North Avenue.
  const lawn = new THREE.Mesh(new THREE.PlaneGeometry(27, 13), mat(0x33523c, 1))
  lawn.rotation.x = -Math.PI / 2
  lawn.position.set(0, 0.02, -40)
  lawn.receiveShadow = true
  group.add(lawn)
  const seats: DistrictSeat[] = []
  const trunkMat = mat(0x4a3428, 0.95)
  const leafMats = [mat(0x3e6b55, 0.95), mat(0x4c7a5c, 0.95)]
  const treeIndex = 0
  // R2 A2: Studio Green trees instanced (4 trees × 4 meshes → 3 calls).
  {
    const trunkMats: THREE.Matrix4[] = []
    const blobMatsByMat: THREE.Matrix4[][] = [[], []]
    const treeSpots: [number, number][] = [[-10, -36], [10, -36], [-6, -44], [7, -45]]
    treeSpots.forEach(([x, z], ti) => {
      trunkMats.push(new THREE.Matrix4().compose(
        new THREE.Vector3(x, 1.35, z), new THREE.Quaternion(), new THREE.Vector3(1, 1, 1)))
      for (const [bx, by, bz, r] of [[0, 3.3, 0, 1.1], [0.7, 2.7, 0.3, 0.75], [-0.6, 2.8, -0.3, 0.7]] as const) {
        const mi = (ti + bx) % 2 === 0 ? 0 : 1
        blobMatsByMat[mi].push(new THREE.Matrix4().compose(
          new THREE.Vector3(x + bx, by, z + bz), new THREE.Quaternion(), new THREE.Vector3(r, r, r)))
      }
      seg(colliders, x - 0.3, z, x + 0.3, z)
    })
    void treeIndex
    const addInst = (geometry: THREE.BufferGeometry, material: THREE.Material, matrices: THREE.Matrix4[]) => {
      const mesh = new THREE.InstancedMesh(geometry, material, matrices.length)
      matrices.forEach((m, i) => mesh.setMatrixAt(i, m))
      mesh.instanceMatrix.needsUpdate = true
      mesh.castShadow = true
      mesh.receiveShadow = true
      group.add(mesh)
    }
    addInst(TREE_TRUNK, trunkMat, trunkMats)
    blobMatsByMat.forEach((matrices, i) => { if (matrices.length) addInst(UNIT_SPHERE, leafMats[i], matrices) })
  }
  const benchMat = mat(0x6b4a33, 0.85)
  const benchSpots: [number, number, number][] = [[0, -38, 0], [-4, -42, Math.PI / 2], [4.5, -42, -Math.PI / 2]]
  benchSpots.forEach(([bx, bz, yaw], i) => {
    group.add(box(1.9, 0.1, 0.55, benchMat, bx, 0.48, bz, yaw))
    group.add(box(0.5, 0.45, 0.5, mat(0x3a2d25, 0.85), bx, 0.22, bz, yaw))
    const dx = Math.cos(yaw) * 0.95
    const dz = -Math.sin(yaw) * 0.95
    seg(colliders, bx - dx, bz - dz, bx + dx, bz + dz)
    seats.push({ id: `studio-green-bench-${i}`, label: 'Studio Green bench', x: bx, z: bz, yaw: yaw + Math.PI / 2, surfaceY: 0.53 })
  })

  return { group, siteGroups, portals, backdropCulls, signs, seats }
}
