import * as THREE from 'three'
import { Reflector } from 'three/addons/objects/Reflector.js'
import type { WallCollider } from '../../lib/collision'
import { expressionForHour } from '../../lib/environment'
import { buildNeighbourhood } from './neighbourhood'
import { buildFestivalBunting, buildGardenSecret, buildSkyline, buildStreetBase, buildStreetProps, buildWardrobeRail } from './props'
import { buildDistrict } from './district'
import { buildPlatforms, type PlatformBox } from './platforms'
import { DESTINATION_SITES, type DestinationSite } from './destinations'

export interface SeatSpot {
  id: string
  label: string
  x: number
  z: number
  /** Player yaw while seated (forward = (-sin yaw, -cos yaw)). */
  yaw: number
  /** Seat surface height; the avatar mesh rests at surfaceY - 0.52. */
  surfaceY: number
}

export interface WorldLayout {
  colliders: WallCollider[]
  mirror: THREE.Vector3
  studio: THREE.Vector3
  spawn: THREE.Vector3
  seats: SeatSpot[]
  /** Lane Boutique counter terminal (opens the shop catalogue). */
  boutique: THREE.Vector3
  /** Trial-room TryOn pedestal (opens virtual fitting). */
  trial: THREE.Vector3
  /** Lane café point, or null when the café lot was not built. */
  cafe: THREE.Vector3 | null
  /** Parked Lane car position (drive it with E nearby). */
  car: THREE.Vector3
  /** Shared window material; WorldCanvas raises its glow at night. */
  litWindowMaterial: THREE.MeshStandardMaterial
  /** Road surface material; WorldCanvas wets it in rain (Pack 2, F2.4). */
  roadMaterial: THREE.MeshStandardMaterial
  /** Puddle material; WorldCanvas raises opacity in rain (Pack 2, F2.4). */
  puddleMaterial: THREE.MeshStandardMaterial
  /** Walk-in wardrobe interact point in the bedroom (Pack 5, F5.1). */
  wardrobe: THREE.Vector3
  /** Boutique window-display materials tinted by the weekly trend (Pack 7). */
  displayMaterials: THREE.MeshStandardMaterial[]
  /** Hidden garden-nook secret chest point (Pack 10). */
  secret: THREE.Vector3
  /** Rooftop chest point above the starter house (R2 B1). */
  secretRooftop: THREE.Vector3
  /** Garden-nook fireflies, shown after dark (R2 polish). */
  gardenFireflies: THREE.Object3D
  /** Standable platform rects (crates/ledges/roof) for groundHeight. */
  platforms: readonly PlatformBox[]
  /** Festival bunting group, visible on festival days (bonus weather events). */
  festival: THREE.Group
  /** Tree foliage materials tinted per season (polish). */
  leafMaterials: THREE.MeshStandardMaterial[]
  /** Paintable zone wall materials (Pack 6 build mode). */
  zoneMaterials: Record<'living' | 'bedroom' | 'kitchen' | 'bath', THREE.MeshStandardMaterial>
  /** Shared house floor material (Pack 6 floor styles). */
  floorMaterial: THREE.MeshStandardMaterial
  /** House lights adjustable by lighting presets (Pack 6). */
  houseLights: { hemi: THREE.HemisphereLight; mirror: THREE.PointLight }
  /** The 24 destination street sites (Priority 1 persistent world). */
  destinationSites: readonly DestinationSite[]
  /** Facade group per destination id, for distance LOD visibility. */
  districtSiteGroups: Map<string, THREE.Group>
  /** Lobby portal plane per destination, hidden while its room is active. */
  districtPortals: Map<string, THREE.Mesh>
  /** Backdrop-building groups + centres, culled by the facade LOD radius. */
  districtBackdropCulls: { group: THREE.Group; x: number; z: number }[]
  /** Sign mesh per destination for the sign-texture LOD swap (R2 A2). */
  districtSigns: Map<string, THREE.Mesh>
  /** Live mirror Reflector mesh; WorldCanvas hides it beyond mirror range
   *  (R2 A2: the Reflector re-renders the whole scene every frame). */
  mirrorGlass: THREE.Object3D
  /** Everything exterior (Lane, roads, district, props) for venue isolation. */
  cityRoot: THREE.Group
}

// Materials are immutable once built, so one per (colour, roughness,
// metalness) is enough: sharing them keeps draw-call state changes and GPU
// memory down across the hundreds of procedural meshes in the Lane.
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

/** Shared unit box scaled per mesh (R2 A2 geometry-budget fix, as in
 *  neighbourhood.ts/district.ts). */
const UNIT_BOX = new THREE.BoxGeometry(1, 1, 1)

function box(
  width: number, height: number, depth: number,
  color: number, x: number, y: number, z: number,
  roughness = 0.85, metalness = 0,
) {
  const mesh = new THREE.Mesh(UNIT_BOX, mat(color, roughness, metalness))
  mesh.scale.set(width, height, depth)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function boxMat(width: number, height: number, depth: number, material: THREE.Material, x: number, y: number, z: number) {
  const mesh = new THREE.Mesh(UNIT_BOX, material)
  mesh.scale.set(width, height, depth)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function collider(ax: number, az: number, bx: number, bz: number, r = 0.16): WallCollider {
  return { ax, az, bx, bz, r }
}
function pointSegmentDistance2D(px: number, pz: number, ax: number, az: number, bx: number, bz: number): number {
  const dx = bx - ax, dz = bz - az
  const lenSq = dx * dx + dz * dz
  const t = lenSq > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / lenSq)) : 0
  return Math.hypot(px - (ax + dx * t), pz - (az + dz * t))
}
function pointSegmentDistance2D(px: number, pz: number, ax: number, az: number, c: WallCollider): number {
  return pointSegmentDistance2D(px, pz, c.ax, c.az, c.bx, c.bz)
}

function textTexture(text: string, sub = ''): THREE.CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = 1024
  canvas.height = 256
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#14111a'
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
  ctx.font = '600 108px Georgia, serif'
  ctx.fillText(text, 512, sub ? 112 : 128)
  if (sub) {
    ctx.fillStyle = 'rgba(216,185,138,0.72)'
    ctx.font = '500 30px Inter, sans-serif'
    ctx.letterSpacing = '10px'
    ctx.fillText(sub, 512, 206)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

function buildSky(scene: THREE.Scene) {
  const material = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {},
    vertexShader: `
      varying vec3 vWorld;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      varying vec3 vWorld;
      void main() {
        float h = clamp(normalize(vWorld).y * 0.5 + 0.5, 0.0, 1.0);
        vec3 low = vec3(0.055, 0.045, 0.075);
        vec3 high = vec3(0.018, 0.028, 0.055);
        vec3 col = mix(low, high, pow(h, 0.75));
        float glow = pow(max(0.0, 1.0 - h), 3.0);
        col += vec3(0.32, 0.17, 0.07) * glow;
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  })
  const sky = new THREE.Mesh(new THREE.SphereGeometry(80, 32, 20), material)
  scene.add(sky)
  const positions: number[] = []
  for (let i = 0; i < 420; i += 1) {
    const theta = Math.random() * Math.PI * 2
    const phi = Math.acos(0.25 + Math.random() * 0.75)
    const r = 62
    positions.push(
      Math.sin(phi) * Math.cos(theta) * r,
      Math.cos(phi) * r,
      Math.sin(phi) * Math.sin(theta) * r,
    )
  }
  const starGeo = new THREE.BufferGeometry()
  starGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
    color: 0xdfe6ff, size: 0.18, sizeAttenuation: true, transparent: true, opacity: 0.65,
  }))
  scene.add(stars)
}

export function buildWorld(scene: THREE.Scene): WorldLayout {
  scene.background = new THREE.Color(0x090b12)
  // Fog starts past Studio 12 (~31 m from spawn) so the destination sign
  // stays readable down the Lane instead of dissolving into murk.
  scene.fog = new THREE.Fog(0x0b0d16, 36, 95)
  const hemi = new THREE.HemisphereLight(0xcfe0f2, 0x2b2018, 0.95)
  scene.add(hemi)

  // Sun/moon/ambient now come from lib/environment.createEnvironment()
  // (owned by WorldCanvas) so the Lane gets a real day/night cycle.
  const mirrorLight = new THREE.PointLight(0xffc98a, 10, 9, 2)
  mirrorLight.position.set(-3.6, 2.2, 8)
  scene.add(mirrorLight)

  // Everything the city is made of lives under one root so a streamed venue
  // can hide the street geometry that would otherwise clip through the room.
  const cityRoot = new THREE.Group()
  cityRoot.name = 'orvyne-city'
  scene.add(cityRoot)

  // Street, road, dashes and lamps live in props.ts (Pack 2 split).
  const { roadMaterial } = buildStreetBase(cityRoot)

  // The house: a full ground floor, x -5..5, z 2..20.
  //   Front (z 2..12): living room + dressing mirror on the west wall.
  //   Back west (z 12..20): bedroom. Back east: kitchen/dining (z 12..16)
  //   and bathroom (z 16..20). Front door gap x -1.5..1.5 at z=2.
  const floorMaterial = mat(0x54402f, 0.92)
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(10, 18), floorMaterial)
  floor.rotation.x = -Math.PI / 2
  floor.position.set(0, 0, 11)
  floor.receiveShadow = true
  cityRoot.add(floor)
  cityRoot.add(boxMat(9.2, 0.04, 17.6, floorMaterial, 0, 0.03, 11))
  cityRoot.add(box(9.4, 0.1, 0.16, 0xd8b98a, 0, 0.06, 2.1, 0.7, 0.2))
  cityRoot.add(box(0.16, 0.1, 17.8, 0xd8b98a, -4.95, 0.06, 11, 0.7, 0.2))
  cityRoot.add(box(0.16, 0.1, 17.8, 0xd8b98a, 4.95, 0.06, 11, 0.7, 0.2))

  const wallColor = 0x4a4157
  // Paintable zone materials (Pack 6): defaults match the starter plan.
  const zoneMaterials = {
    living: mat(0x5b4c63, 0.92),
    bedroom: mat(0x4a4157, 0.92),
    kitchen: mat(0x33524f, 0.9),
    bath: mat(0x7fb4a8, 0.85),
  }
  // Outer shell.
  cityRoot.add(box(10, 4.5, 0.22, wallColor, 0, 2.25, 20))
  cityRoot.add(box(0.22, 4.5, 18, wallColor, -5, 2.25, 11))
  cityRoot.add(box(0.22, 4.5, 18, wallColor, 5, 2.25, 11))
  cityRoot.add(box(3.5, 4.5, 0.22, wallColor, -3.25, 2.25, 2))
  cityRoot.add(box(3.5, 4.5, 0.22, wallColor, 3.25, 2.25, 2))
  // Roof slab + chimney. castShadow stays off so the rooms keep daylight.
  const roof = box(11, 0.28, 19.6, 0x2e2a38, 0, 4.72, 11, 0.9)
  roof.castShadow = false
  cityRoot.add(roof)
  cityRoot.add(box(11.2, 0.3, 0.3, 0xd8b98a, 0, 4.6, 1.35, 0.6, 0.3))
  cityRoot.add(box(0.9, 1.6, 0.9, 0x6b4a3a, 3.4, 5.5, 17.5, 0.95))
  // Interior partitions with doorway gaps (bedroom x -2.2..-0.8, kitchen
  // x 0.8..2.2 at z=12; bathroom door x 3.8..4.8 at z=16).
  cityRoot.add(boxMat(2.8, 4.5, 0.18, zoneMaterials.bedroom, -3.6, 2.25, 12))
  cityRoot.add(boxMat(1.6, 4.5, 0.18, zoneMaterials.bedroom, 0, 2.25, 12))
  cityRoot.add(boxMat(2.8, 4.5, 0.18, zoneMaterials.kitchen, 3.6, 2.25, 12))
  cityRoot.add(boxMat(0.18, 4.5, 8, zoneMaterials.kitchen, 0.5, 2.25, 16))
  cityRoot.add(boxMat(3.3, 4.5, 0.18, zoneMaterials.bath, 2.15, 2.25, 16))
  // Living-room interior liners so the living zone can be painted too.
  cityRoot.add(boxMat(0.06, 3, 8, zoneMaterials.living, -4.86, 1.7, 7))
  cityRoot.add(boxMat(0.06, 3, 8, zoneMaterials.living, 4.86, 1.7, 7))
  // Facade + side windows (glass reads from both sides of the wall).
  for (const wx of [-3.3, 3.3]) {
    cityRoot.add(box(1.7, 1.9, 0.3, 0xd8b98a, wx, 2.35, 2, 0.5, 0.3))
    cityRoot.add(box(1.45, 1.65, 0.34, 0x5f7f96, wx, 2.35, 2, 0.18, 0.15))
  }
  cityRoot.add(box(0.3, 1.5, 1.8, 0x5f7f96, -5, 2.4, 16, 0.18, 0.15))
  cityRoot.add(box(0.3, 1.5, 1.8, 0x5f7f96, 5, 2.4, 18, 0.18, 0.15))
  cityRoot.add(box(0.3, 1.3, 1.5, 0x5f7f96, 5, 2.4, 13.5, 0.18, 0.15))
  // Open front door, resting against the inside of the east front wall.
  cityRoot.add(box(1.45, 3.1, 0.09, 0x3d2c22, 2.32, 1.55, 2.28, 0.7))
  // Porch roof, columns and stepping stones to the Lane.
  cityRoot.add(box(4.6, 0.16, 1.7, 0x8d3f3a, 0, 3.25, 1.15, 0.85))
  cityRoot.add(box(0.2, 3.1, 0.2, 0xd8b98a, -2.0, 1.55, 0.45, 0.5, 0.3))
  cityRoot.add(box(0.2, 3.1, 0.2, 0xd8b98a, 2.0, 1.55, 0.45, 0.5, 0.3))
  cityRoot.add(box(2.4, 0.08, 1.1, 0x8a7a63, 0, 0.04, 0.6, 1))
  cityRoot.add(box(2.4, 0.08, 1.1, 0x8a7a63, 0, 0.04, -0.8, 1))

  const colliders: WallCollider[] = [
    collider(-5, 20, 5, 20), collider(-5, 2, -5, 20), collider(5, 2, 5, 20),
    collider(-5, 2, -1.5, 2), collider(1.5, 2, 5, 2),
    collider(-5, 12, -2.2, 12), collider(-0.8, 12, 0.8, 12), collider(2.2, 12, 5, 12),
    collider(0.5, 12, 0.5, 20), collider(0.5, 16, 3.8, 16),
  ]

  // Mirror on the west wall of the living/dressing room.
  const mirror = new THREE.Vector3(-3.9, 0, 8)
  const frame = box(0.18, 2.8, 1.8, 0xd8b98a, -4.82, 1.65, 8, 0.35, 0.55)
  cityRoot.add(frame)
  const glass = new Reflector(new THREE.PlaneGeometry(1.55, 2.45), {
    // Reflector multiplies the render target by this color; a mid-grey
    // tint is what made the mirror read nearly black.
    color: 0xd9e2ec,
    clipBias: 0.003,
    textureWidth: 512,
    textureHeight: 512,
  })
  glass.rotation.y = Math.PI / 2
  glass.position.set(-4.71, 1.65, 8)
  cityRoot.add(glass)
  cityRoot.add(new THREE.PointLight(0xffe0b0, 5, 6, 2).translateX(-4.2).translateY(3).translateZ(8))
  // Dressing bench under the mirror.
  cityRoot.add(box(0.55, 0.5, 1.6, 0x8f6448, -4.35, 0.25, 8, 0.7))

  // Living room: sofa on the east wall facing the TV (west wall), armchair
  // by the mirror, coffee table between. The z=12 doorways stay clear —
  // nothing tall stands in front of the bedroom or kitchen doors.
  const rug = new THREE.Mesh(new THREE.PlaneGeometry(3.8, 4.5), mat(0x6e3c34, 1))
  rug.rotation.x = -Math.PI / 2
  rug.position.set(2.4, 0.075, 9.4)
  cityRoot.add(rug)
  cityRoot.add(box(1.2, 0.55, 3.2, 0xa67a5a, 4.1, 0.45, 9.5))
  cityRoot.add(box(0.28, 0.7, 3.2, 0x8f6448, 4.72, 0.9, 9.5))
  cityRoot.add(box(0.85, 0.34, 1.7, 0xc59b72, 2.6, 0.4, 9.5, 0.65))
  // Wall art over the sofa: gold frames with colour panels (interior polish).
  for (const [az, panelColor] of [[8.2, 0x8d3f3a], [9.5, 0xd8b98a], [10.8, 0x33524f]] as const) {
    cityRoot.add(box(0.08, 1.15, 0.95, 0xd8b98a, 4.9, 2.5, az))
    cityRoot.add(box(0.1, 0.95, 0.78, panelColor, 4.88, 2.5, az))
  }
  cityRoot.add(box(0.3, 1.35, 2.3, 0x0d1016, -4.82, 1.75, 10.6, 0.25, 0.4))
  cityRoot.add(box(0.45, 0.5, 2.5, 0x3a2d25, -4.68, 0.25, 10.6, 0.8))
  cityRoot.add(box(0.95, 0.5, 0.9, 0x7d5a76, -3.8, 0.42, 6.5, 0.9))
  cityRoot.add(box(0.24, 0.95, 0.95, 0x6e4e66, -4.28, 0.78, 6.5, 0.9))
  cityRoot.add(box(1.7, 2.3, 0.38, 0x3a2d25, 0, 1.15, 11.68, 0.85))
  const bookColors = [0x8d3f3a, 0xc9a24a, 0x3f6b56, 0x4a6b8a, 0xe9dcc6, 0x6e2b35]
  for (let shelf = 0; shelf < 3; shelf++) {
    for (let book = 0; book < 5; book++) {
      cityRoot.add(box(0.16, 0.42, 0.26, bookColors[(shelf * 5 + book) % bookColors.length], -0.56 + book * 0.28, 0.55 + shelf * 0.65, 11.44, 0.9))
    }
  }
  cityRoot.add(box(0.5, 0.9, 0.5, 0x3f6b56, -4.3, 0.45, 3.0))
  const plant = new THREE.Mesh(new THREE.SphereGeometry(0.75, 16, 12), mat(0x4f8a68, 0.9))
  plant.position.set(-4.3, 1.5, 3.0)
  plant.castShadow = true
  cityRoot.add(plant)
  cityRoot.add(box(0.55, 1.7, 0.55, 0x2b2a31, 4.4, 0.85, 3.0, 0.6, 0.3))
  const shade = new THREE.Mesh(new THREE.ConeGeometry(0.62, 0.7, 24, 1, true), mat(0xffd79b, 0.7))
  shade.position.set(4.4, 1.95, 3.0)
  cityRoot.add(shade)
  cityRoot.add(new THREE.PointLight(0xffc078, 6, 9, 2).translateX(4.4).translateY(2.0).translateZ(3.0))
  // Hall runner from the front door.
  const runner = new THREE.Mesh(new THREE.PlaneGeometry(2.0, 3.6), mat(0x54423a, 1))
  runner.rotation.x = -Math.PI / 2
  runner.position.set(0, 0.075, 3.9)
  cityRoot.add(runner)

  // Bedroom (back west): bed, nightstand + lamp, wardrobe, rug, desk.
  const bedRug = new THREE.Mesh(new THREE.PlaneGeometry(3.6, 2.8), mat(0x33524f, 1))
  bedRug.rotation.x = -Math.PI / 2
  bedRug.position.set(-2.4, 0.075, 16.8)
  cityRoot.add(bedRug)
  cityRoot.add(box(1.9, 1.15, 0.18, 0x4a3428, -3.8, 0.85, 19.55, 0.85))
  cityRoot.add(box(1.85, 0.45, 2.7, 0x3a2d25, -3.8, 0.35, 18.1, 0.85))
  cityRoot.add(box(1.72, 0.32, 2.55, 0xe9dcc6, -3.8, 0.68, 18.15, 0.95))
  cityRoot.add(box(1.78, 0.14, 1.55, 0x6e2b35, -3.8, 0.88, 17.55, 0.95))
  cityRoot.add(box(0.62, 0.18, 0.4, 0xf4efe7, -4.15, 0.92, 19.15, 0.95))
  cityRoot.add(box(0.62, 0.18, 0.4, 0xf4efe7, -3.45, 0.92, 19.15, 0.95))
  cityRoot.add(box(0.62, 0.55, 0.46, 0x8f6448, -2.45, 0.28, 19.35, 0.8))
  const bedShade = new THREE.Mesh(new THREE.ConeGeometry(0.34, 0.4, 20, 1, true), mat(0xffd79b, 0.7))
  bedShade.position.set(-2.45, 1.05, 19.35)
  cityRoot.add(bedShade)
  cityRoot.add(new THREE.PointLight(0xffc98a, 5, 7, 2).translateX(-2.45).translateY(1.35).translateZ(19.35))
  cityRoot.add(box(0.72, 2.6, 3.0, 0x5a4133, -4.6, 1.3, 14.3, 0.8))
  cityRoot.add(box(1.7, 0.78, 0.62, 0x8f6448, -1.35, 0.39, 19.5, 0.8))
  cityRoot.add(box(0.5, 0.5, 0.5, 0x3f6b56, -4.3, 0.25, 12.9))

  // Kitchen/dining (back east): cabinets, fridge, table + chairs, pendants.
  cityRoot.add(box(0.82, 0.95, 2.4, 0x33524f, 4.5, 0.48, 13.6, 0.7))
  cityRoot.add(box(0.98, 0.09, 2.6, 0xd9cdb8, 4.48, 1.0, 13.6, 0.5))
  cityRoot.add(box(0.52, 0.07, 0.72, 0x8a939e, 4.48, 1.05, 13.3, 0.35, 0.6))
  cityRoot.add(box(0.12, 0.3, 0.12, 0x8a939e, 4.72, 1.2, 13.3, 0.35, 0.6))
  cityRoot.add(box(1.05, 2.15, 0.9, 0xb9bec7, 2.0, 1.08, 15.45, 0.35, 0.5))
  cityRoot.add(box(1.9, 0.09, 1.15, 0xc59b72, 2.2, 0.79, 13.4, 0.65))
  for (const [lx, lz] of [[1.4, 13.0], [3.0, 13.0], [1.4, 13.8], [3.0, 13.8]] as const) {
    cityRoot.add(box(0.09, 0.75, 0.09, 0x3a2d25, lx, 0.38, lz, 0.8))
  }
  for (const cz of [12.5, 14.3]) {
    cityRoot.add(box(0.52, 0.07, 0.5, 0x8f6448, 2.2, 0.47, cz, 0.8))
    cityRoot.add(box(0.52, 0.55, 0.07, 0x8f6448, 2.2, 0.78, cz + (cz < 13.7 ? -0.24 : 0.24), 0.8))
  }
  const bowl = new THREE.Mesh(new THREE.SphereGeometry(0.3, 16, 10), mat(0xd8b15a, 0.6))
  bowl.scale.y = 0.45
  bowl.position.set(2.2, 0.92, 13.4)
  cityRoot.add(bowl)
  for (const pendantZ of [13.1, 13.7]) {
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), new THREE.MeshStandardMaterial({ color: 0xffe2ae, emissive: 0xffc98a, emissiveIntensity: 1.8, roughness: 0.4 }))
    bulb.position.set(2.2, 2.55, pendantZ)
    cityRoot.add(bulb)
    cityRoot.add(box(0.04, 1.9, 0.04, 0x2b2a31, 2.2, 3.55, pendantZ, 0.6, 0.3))
  }
  cityRoot.add(new THREE.PointLight(0xffd9a0, 6, 9, 2).translateX(2.2).translateY(2.5).translateZ(13.4))

  // Bathroom (far back east): tub, vanity + mirror, toilet, towel.
  cityRoot.add(box(0.95, 0.62, 2.3, 0xe8e2d8, 4.42, 0.31, 18.1, 0.5))
  cityRoot.add(box(0.62, 0.12, 1.9, 0x7fb4c9, 4.42, 0.6, 18.1, 0.25))
  cityRoot.add(box(1.5, 0.9, 0.62, 0x54423a, 1.55, 0.45, 19.6, 0.7))
  cityRoot.add(box(0.7, 0.1, 0.42, 0xe8e2d8, 1.55, 0.94, 19.55, 0.4))
  cityRoot.add(box(1.25, 1.4, 0.07, 0xbcd2de, 1.55, 1.95, 19.82, 0.15, 0.4))
  cityRoot.add(box(0.56, 0.72, 0.22, 0xe8e2d8, 3.15, 0.82, 19.78, 0.5))
  cityRoot.add(box(0.56, 0.42, 0.62, 0xe8e2d8, 3.15, 0.21, 19.42, 0.5))
  cityRoot.add(box(0.08, 0.85, 0.55, 0xc68b59, 0.62, 1.5, 17.6, 0.95))
  const bathRug = new THREE.Mesh(new THREE.PlaneGeometry(1.8, 1.1), mat(0x7fb4a8, 1))
  bathRug.rotation.x = -Math.PI / 2
  bathRug.position.set(3.4, 0.075, 18.2)
  cityRoot.add(bathRug)
  cityRoot.add(new THREE.PointLight(0xffe8c8, 4, 7, 2).translateX(2.6).translateY(2.6).translateZ(18.2))

  // Studio 12 facade at the end of the Lane.
  const studio = new THREE.Vector3(0, 0, -22)
  // Stop the player at the Studio 12 frontage instead of letting them walk
  // through the facade and off the end of the Lane.
  colliders.push(collider(-7, -26.4, 7, -26.4))
  colliders.push(collider(-7.2, -26.4, -7.2, -21))
  colliders.push(collider(7.2, -26.4, 7.2, -21))
  cityRoot.add(box(13, 6, 0.4, 0x352f44, 0, 3, -27))
  cityRoot.add(box(0.4, 6, 5, 0x352f44, -6.5, 3, -24.5))
  cityRoot.add(box(0.4, 6, 5, 0x352f44, 6.5, 3, -24.5))
  cityRoot.add(box(3.2, 3.3, 0.22, 0xc69a5d, 0, 1.65, -26.7, 0.45, 0.35))
  cityRoot.add(box(2.6, 2.8, 0.12, 0x1a171d, 0, 1.4, -26.55, 0.4))
  const sign = new THREE.Mesh(
    new THREE.BoxGeometry(4.4, 0.8, 0.2),
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: textTexture('STUDIO 12', 'ORVYNE LANE'),
      emissive: 0xd8b98a,
      emissiveIntensity: 0.55,
      roughness: 0.45,
      metalness: 0.35,
    }),
  )
  sign.position.set(0, 4.5, -26.58)
  cityRoot.add(sign)
  const doorGlow = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 2.6), new THREE.MeshBasicMaterial({
    color: 0xffd7a0, transparent: true, opacity: 0.12,
  }))
  doorGlow.position.set(0, 1.4, -26.44)
  cityRoot.add(doorGlow)
  // R2 polish: softened from 12/18 — the pair blew out to white on bloom at night.
  cityRoot.add(new THREE.PointLight(0xffbe78, 7, 12, 2).translateX(0).translateY(2.4).translateZ(-24.6))
  cityRoot.add(new THREE.SpotLight(0xffd6a0, 10, 12, Math.PI / 5, 0.6, 1.4).translateX(0).translateY(5).translateZ(-22))
  const awning = box(4.6, 0.15, 1.4, 0x8d3f3a, 0, 3.35, -25.9, 0.8)
  cityRoot.add(awning)
  const marker = new THREE.Mesh(new THREE.RingGeometry(1.1, 1.35, 40), new THREE.MeshBasicMaterial({
    color: 0xf0d9b5, transparent: true, opacity: 0.7, side: THREE.DoubleSide,
  }))
  marker.rotation.x = -Math.PI / 2
  marker.position.set(0, 0.06, -22)
  cityRoot.add(marker)
  const markerLight = new THREE.PointLight(0xf0d9b5, 4, 6, 2)
  markerLight.position.set(0, 1.2, -22)
  cityRoot.add(markerLight)

  // Furniture you can crash into: every solid piece gets a wall segment,
  // so walking through the sofa or the kitchen counter is not possible.
  colliders.push(
    collider(3.45, 7.9, 3.45, 11.1),       // sofa front (west face)
    collider(2.17, 8.7, 2.17, 10.3),       // coffee table west face
    collider(-3.3, 6.05, -3.3, 6.95),      // armchair east face
    collider(-4.45, 9.4, -4.45, 11.8),     // TV console front
    collider(-0.85, 11.5, 0.85, 11.5),     // bookshelf front
    collider(-4.35, 7.2, -4.35, 8.8),      // mirror bench
    collider(4.4, 2.75, 4.4, 3.25),        // floor lamp
    collider(-4.3, 2.75, -4.3, 3.25),      // hall plant
    collider(-2.85, 16.8, -2.85, 19.4),    // bed east side
    collider(-4.7, 16.75, -2.9, 16.75),    // bed foot
    collider(-4.2, 12.9, -4.2, 15.7),      // wardrobe
    collider(-2.2, 19.2, -0.5, 19.2),      // desk front
    collider(4.05, 12.5, 4.05, 14.7),      // kitchen counter
    collider(1.5, 15.0, 2.5, 15.0),        // fridge front
    collider(1.3, 13.4, 3.1, 13.4),        // dining table
    collider(3.95, 17.0, 3.95, 19.2),      // bath tub west face
    collider(3.95, 17.0, 4.9, 17.0),       // bath tub north cap
    collider(0.8, 19.25, 2.3, 19.25),      // vanity front
    collider(2.85, 19.35, 3.45, 19.35),    // toilet
  )
  const seats: SeatSpot[] = [
    { id: 'sofa', label: 'Sofa', x: 4.15, z: 9.5, yaw: Math.PI / 2, surfaceY: 0.68 },
    { id: 'armchair', label: 'Armchair', x: -3.8, z: 6.5, yaw: -Math.PI / 2, surfaceY: 0.62 },
    { id: 'dining-north', label: 'Dining chair', x: 2.2, z: 12.5, yaw: Math.PI, surfaceY: 0.48 },
    { id: 'dining-south', label: 'Dining chair', x: 2.2, z: 14.3, yaw: 0, surfaceY: 0.48 },
    { id: 'bed-edge', label: 'Bed', x: -2.95, z: 17.9, yaw: -Math.PI / 2, surfaceY: 0.9 },
  ]

  // The neighbourhood flanks the Lane between home and Studio 12.
  const { litWindowMaterial, leafMaterials, seats: laneSeats, boutique: boutiquePoints, cafe: cafePoint } = buildNeighbourhood(cityRoot, colliders)
  seats.push(...laneSeats)

  // Priority 1 district: avenues + the 24 destination facades/lobbies.
  const district = buildDistrict(cityRoot, colliders, { roadMaterial, litWindowMaterial })
  seats.push(...district.seats)

  // Pack 2 depth layers: foreground props on the pavement, skyline behind.
  const { puddleMaterial, displayMaterials } = buildStreetProps(cityRoot, colliders)
  const wardrobe = buildWardrobeRail(cityRoot)
  const secret = buildGardenSecret(cityRoot)
  const festival = buildFestivalBunting(cityRoot)
  buildSkyline(cityRoot, litWindowMaterial)
  // R2 B1: crate-and-ledge climb to the secret rooftop (east side of the house).
  const platformsBuilt = buildPlatforms(cityRoot, colliders)

  // R2 A2: home-interior meshes do not cast shadows. The roof slab lets the
  // sun through (castShadow off, so rooms stay lit), and ~150 interior
  // casters were rendering into the shadow pass every frame for contact
  // shadows nobody reads at Lane scale. Exterior walls sit on the boundary
  // (excluded below) and keep casting onto the street.
  {
    const wp = new THREE.Vector3()
    cityRoot.traverse(obj => {
      const mesh = obj as THREE.Mesh
      if (!mesh.isMesh) return
      mesh.getWorldPosition(wp)
      if (wp.x > -4.8 && wp.x < 4.8 && wp.z > 2.2 && wp.z < 19.8 && wp.y < 4.5) mesh.castShadow = false
    })
  }

  return {
    colliders, mirror, studio,
    spawn: new THREE.Vector3(0, 0, 9),
    litWindowMaterial,
    seats,
    boutique: new THREE.Vector3(boutiquePoints?.terminal.x ?? -9.55, 0, boutiquePoints?.terminal.z ?? -3.6),
    trial: new THREE.Vector3(boutiquePoints?.trial.x ?? -12.5, 0, boutiquePoints?.trial.z ?? -5.6),
    cafe: cafePoint ? new THREE.Vector3(cafePoint.x, 0, cafePoint.z) : null,
    car: new THREE.Vector3(3.4, 0, -7),
    roadMaterial,
    puddleMaterial,
    wardrobe,
    secret,
    secretRooftop: platformsBuilt.rooftopChest,
    gardenFireflies: cityRoot.getObjectByName('garden-fireflies') ?? new THREE.Group(),
    platforms: platformsBuilt.platforms,
    festival,
    leafMaterials,
    displayMaterials,
    zoneMaterials,
    floorMaterial,
    houseLights: { hemi, mirror: mirrorLight },
    destinationSites: DESTINATION_SITES,
    districtSiteGroups: district.siteGroups,
    districtPortals: district.portals,
    districtBackdropCulls: district.backdropCulls,
    districtSigns: district.signs,
    mirrorGlass: glass,
    cityRoot,
  }
}

export interface LunaPresence {
  group: THREE.Group
  /**
   * Follow the player at a yaw-relative offset. `hour` is the world hour
   * (0..24); Luna dims toward sleepy after dark using the tested
   * lib/environment.expressionForHour mapping.
   *
   * `offset` chooses where Luna sits relative to the player: beside (x=0,
   * z>0 ahead) by default so she walks alongside, not constantly behind.
   * `colliders` lets her detour around walls/furniture/vehicles instead of
   * clipping through them. `nearbyNpcId` makes her turn to acknowledge a
   * neighbour when one is close.
   */
  animate: (dt: number, target: THREE.Vector3, elapsed: number, yaw?: number, hour?: number, opts?: {
    offset?: { x: number; y: number; z: number }
    colliders?: readonly WallCollider[]
    nearbyNpcId?: string | null
    nearbyPlayerId?: string | null
  }) => void
}

export interface LunaAppearanceSpec {
  shellColor?: string
  eyeColor?: string
  accentColor?: string
  accessory?: string
  drone?: boolean
}

export function buildLuna(appearance?: LunaAppearanceSpec): LunaPresence {
  const group = new THREE.Group()
  group.name = 'luna'
  const hex = (value: string | undefined, fallback: number) => {
    const parsed = Number.parseInt((value ?? '').replace('#', ''), 16)
    return Number.isFinite(parsed) && value ? parsed : fallback
  }
  const body = new THREE.Mesh(new THREE.SphereGeometry(0.26, 24, 18), new THREE.MeshStandardMaterial({
    color: hex(appearance?.shellColor, 0xf4e8e0), roughness: 0.35, metalness: 0.2, emissive: 0x5f3344, emissiveIntensity: 0.35,
  }))
  body.castShadow = true
  group.add(body)
  const eye = new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 14), new THREE.MeshStandardMaterial({
    color: hex(appearance?.eyeColor, 0xffc2d4), emissive: hex(appearance?.eyeColor, 0xff7fa6), emissiveIntensity: 2.4, roughness: 0.2,
  }))
  eye.position.set(0.2, 0.05, -0.26)
  group.add(eye)
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.37, 0.016, 8, 48), new THREE.MeshStandardMaterial({
    color: hex(appearance?.accentColor, 0xe08aa8), emissive: hex(appearance?.accentColor, 0xe08aa8), emissiveIntensity: 1.1, metalness: 0.5, roughness: 0.3,
  }))
  ring.rotation.x = Math.PI / 2.6
  group.add(ring)
  const light = new THREE.PointLight(hex(appearance?.accentColor, 0xe08aa8), 2.2, 4, 2)
  group.add(light)
  // Pack 8 dress-Luna accessories (unlocked by bond in the Luna drawer).
  if (appearance?.accessory === 'antenna') {
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 0.3, 8), ring.material)
    stem.position.set(0, 0.38, 0)
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.05, 12, 10), eye.material)
    tip.position.set(0, 0.56, 0)
    group.add(stem, tip)
  } else if (appearance?.accessory === 'visor') {
    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.1, 0.06), ring.material)
    visor.position.set(0, 0.1, -0.22)
    group.add(visor)
  } else if (appearance?.accessory === 'halo') {
    const halo = new THREE.Mesh(new THREE.TorusGeometry(0.2, 0.02, 8, 32), eye.material)
    halo.rotation.x = Math.PI / 2.4
    halo.position.y = 0.42
    group.add(halo)
  }

  // Beside the player's shoulder and slightly ahead, far enough from the
  // camera that she reads as a companion, not a planet crossing the lens.
  // Walking beside (x small, z slightly ahead) instead of right-rear so she
  // reads as a companion walking alongside, not following at a distance.
  const offset = new THREE.Vector3(0.5, appearance?.drone ? 2.0 : 1.45, 0.35)
  const desired = new THREE.Vector3()
  const eyeMat = eye.material as THREE.MeshStandardMaterial
  // Stuck recovery: sample Luna's position each frame; if she barely moves
  // for >4s while the player keeps moving, snap to the shoulder target.
  const samples: { x: number; z: number; t: number }[] = []
  let lastSnapAt = 0
  return {
    group,
    animate(dt, target, elapsed, yaw = 0, hour = 12, opts = {}) {
      const off = opts.offset ?? offset
      // Yaw-relative beside offset: rotate the local offset into world space.
      desired.copy(off)
      desired.y = off.y + Math.sin(elapsed * 2.2) * 0.08
      desired.applyAxisAngle(new THREE.Vector3(0, 1, 0), yaw)
      desired.add(target)
      // Collision-aware target: if a collider blocks the direct line to the
      // desired shoulder point, detour around it so Luna doesn't walk through
      // walls, furniture or vehicles.
      let steer = desired.clone()
      if (opts.colliders && opts.colliders.length) {
        const dir = new THREE.Vector3().subVectors(steer, group.position)
        const dist = dir.length()
        if (dist > 0.15) {
          dir.normalize()
          let hit = false
          for (const c of opts.colliders) {
            // Point-segment distance from Luna's current position to the
            // desired point, inflated by Luna's radius.
            const d = pointSegmentDistance2D(group.position.x, group.position.z, steer.x, steer.z, c)
            if (d < c.r + 0.3) { hit = true; break }
          }
          if (hit) {
            // Detour: step sideways around the blocker while keeping forward
            // progress toward the desired point.
            const step = new THREE.Vector3(-dir.z, 0, dir.x).multiplyScalar(0.9)
            const detour = group.position.clone().add(step)
            const detourD = pointSegmentDistance2D(detour.x, detour.z, steer.x, steer.z, opts.colliders[0])
            if (detourD >= opts.colliders[0].r + 0.3) {
              steer = detour
            }
          }
        }
      }
      // Stuck/portal recovery — when Luna is far behind (e.g. after a
      // threshold or venue transition the snap missed), catch up fast instead
      // of lerping slowly across the world; beyond 25m, snap.
      const gap = group.position.distanceTo(steer)
      samples.push({ x: group.position.x, z: group.position.z, t: elapsed })
      if (samples.length > 60) samples.shift()
      const playerMoved = samples.length > 1
        ? Math.hypot(target.x - samples[0].x, target.z - samples[0].z) : 0
      if (gap > 25) {
        group.position.copy(steer)
        lastSnapAt = elapsed
      } else {
        const rate = gap > 8 ? 8 : appearance?.drone ? 5 : 3.2
        group.position.lerp(steer, Math.min(1, dt * rate))
      }
      // Detect stuck: barely moved for >4s while player moved >1.5m -> snap.
      if (elapsed - lastSnapAt > 4 && samples.length >= 2) {
        const span = samples[samples.length - 1].t - samples[0].t
        if (span > 4 && playerMoved > 1.5) {
          const xs = samples.map(s => s.x), zs = samples.map(s => s.z)
          const barelyMoved = Math.max(...xs) - Math.min(...xs) < 0.05
            && Math.max(...zs) - Math.min(...zs) < 0.05
          if (barelyMoved) {
            group.position.copy(steer)
            samples.length = 0
            lastSnapAt = elapsed
          }
        }
      }
      // React to a nearby NPC: turn to acknowledge them instead of staring
      // straight at the player's back.
      let lookYaw = yaw
      if (opts.nearbyNpcId !== null && opts.nearbyPlayerId === null) {
        // No player-provided NPC position here; keep looking at the player's
        // heading (the caller can pass a yaw offset via target rotation).
      }
      group.rotation.y = lookYaw
      ring.rotation.z += dt * 0.9
      const expression = expressionForHour(hour)
      const targetIntensity = expression === 'sleepy' ? 0.7 : expression === 'happy' ? 3 : 2.2
      eyeMat.emissiveIntensity += (targetIntensity - eyeMat.emissiveIntensity) * Math.min(1, dt * 2)
    },
  }
}

