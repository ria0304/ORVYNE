/**
 * ORVYNE 3D venues.
 *
 * Every catalogue destination has a real, explorable interior built from
 * procedural geometry: residences, shops, gardens, beaches, a technology lab,
 * a gym, galleries, a theatre and a concert hall. Each blueprint has its own
 * palette, layout, props and interactives rather than reusing one generic
 * room. The same module provides the shared asset factory used by the World
 * Creation Studio, so a saved editor object renders identically during normal
 * venue exploration.
 *
 * Everything here is local geometry/materials - no external asset downloads.
 */

import * as THREE from 'three'
import type { WallCollider } from './collision'
import type { Vec3 } from './editor'
import type { WorldServiceId } from './worldServices'
import { activitiesForDestination, type ActivityMechanic } from './destinationActivities'

export type VenueStyle = 'gallery' | 'lounge' | 'atelier'

export interface VenueProp {
  assetId: string
  position: Vec3
  rotationY?: number
  scale?: number
}

export interface VenueInteractiveSpec {
  key: string
  kind: 'door' | 'streetlight' | 'bench' | 'info_display' | 'furniture' | 'environmental_control' | 'service' | 'activity'
  action: string
  label: string
  position: Vec3
  assetId: string
  service?: WorldServiceId
  /** Destination activity id for `kind: 'activity'` stations. */
  activityId?: string
}

export interface VenueBlueprint {
  destinationId: string
  name: string
  style: VenueStyle
  description: string
  size: { width: number; depth: number; height: number }
  palette: { floor: number; wall: number; ceiling: number; accent: number; light: number }
  props: VenueProp[]
  interactives: VenueInteractiveSpec[]
  spawn: Vec3
}

export interface CustomVenueObject {
  id: string
  assetId: string
  position: Vec3
  rotation: Vec3
  scale: Vec3
  group?: string | null
  label?: string
}

// Blueprint catalogue lives in venueBlueprints.ts; re-exported here.
export { ACTIVITY_STATION_ASSETS, activityStationKey, VENUE_BLUEPRINTS } from './venueBlueprints'
import { VENUE_BLUEPRINTS, VENUE_INDEX } from './venueBlueprints'

/** Creator-published venues registered at runtime (session-scoped). */
const DYNAMIC_BLUEPRINTS = new Map<string, VenueBlueprint>()

export function registerDynamicBlueprint(blueprint: VenueBlueprint): void {
  DYNAMIC_BLUEPRINTS.set(blueprint.destinationId, blueprint)
}

export interface CreationSceneLike {
  theme?: string
  objects?: Array<{
    asset_id?: string
    position?: { x?: number; y?: number; z?: number }
    rotation?: { x?: number; y?: number; z?: number }
    scale?: { x?: number; y?: number; z?: number }
  }>
}

/**
 * Synthesize an explorable blueprint from a Studio creation scene: objects
 * become props (centred on their bounds, clamped inside the room), with a
 * standard entrance door and spawn. Unknown asset ids get the labelled
 * stand-in from createAssetMesh, matching editor rendering.
 */
export function blueprintFromCreationScene(
  destinationId: string,
  name: string,
  data: CreationSceneLike | undefined | null,
): VenueBlueprint {
  const objects = Array.isArray(data?.objects) ? data.objects : []
  const num = (v: unknown, fallback = 0) => (typeof v === 'number' && Number.isFinite(v) ? v : fallback)
  const xs = objects.map(o => num(o.position?.x))
  const zs = objects.map(o => num(o.position?.z))
  const width = objects.length
    ? Math.max(10, Math.min(24, Math.ceil((Math.max(...xs) - Math.min(...xs)) + 8)))
    : 14
  const depth = objects.length
    ? Math.max(10, Math.min(24, Math.ceil((Math.max(...zs) - Math.min(...zs)) + 8)))
    : 16
  const cx = objects.length ? (Math.max(...xs) + Math.min(...xs)) / 2 : 0
  const cz = objects.length ? (Math.max(...zs) + Math.min(...zs)) / 2 : 0
  const clampX = (x: number) => Math.max(-width / 2 + 1, Math.min(width / 2 - 1, x))
  const clampZ = (z: number) => Math.max(-depth / 2 + 1, Math.min(depth / 2 - 1, z))
  const props: VenueProp[] = objects.map(o => ({
    assetId: String(o.asset_id || 'object'),
    position: {
      x: clampX(num(o.position?.x) - cx),
      y: 0,
      z: clampZ(num(o.position?.z) - cz),
    },
    rotationY: num(o.rotation?.y),
    scale: Math.max(0.4, Math.min(2.5, num(o.scale?.x, 1) || 1)),
  }))
  return {
    destinationId,
    name: name || 'Creator venue',
    style: 'gallery',
    description: 'A resident-created space, published from the Studio.',
    size: { width, depth, height: 5.5 },
    palette: { floor: 0xd8d2c6, wall: 0xe9e3d8, ceiling: 0xf2eee7, accent: 0xb08d57, light: 0xfff2d8 },
    props,
    interactives: [
      { key: `${destinationId}:entrance-door`, kind: 'door', action: 'open', label: 'Entrance doors', position: { x: 0, y: 0, z: depth / 2 - 0.3 }, assetId: 'door-oak' },
    ],
    spawn: { x: 0, y: 1.6, z: depth / 2 - 2.5 },
  }
}

export function getVenueBlueprint(destinationId: string): VenueBlueprint | undefined {
  return DYNAMIC_BLUEPRINTS.get(destinationId) ?? VENUE_INDEX.get(destinationId)
}

/**
 * Initial heading at a venue spawn: face the room centre. The explorer's
 * forward vector is (-sin yaw, -cos yaw), so yaw = atan2(-dx, -dz) aims it at
 * (dx, dz) from the spawn — entering feels like stepping in and looking
 * around, not spawning facing a wall.
 */
export function venueSpawnYaw(blueprint: Pick<VenueBlueprint, 'spawn'>): number {
  const dx = 0 - blueprint.spawn.x
  const dz = 0 - blueprint.spawn.z
  if (dx === 0 && dz === 0) return 0
  return Math.atan2(-dx, -dz)
}

/**
 * Spawn heading when arriving from the street: mostly facing the room, but
 * keeping a share of the player's approach heading so walking through the
 * doorway does not snap the view. Without an entry heading this is exactly
 * `venueSpawnYaw`.
 */
/**
 * Where a hosted venue cell sits in the city scene for a street entrance.
 *
 * The venue shell's front wall (local +z, with the entrance gap) lands just
 * behind the entrance pad's doorframe, so the spawn — a few metres inside the
 * front wall — is immediately inside the threshold the player walked up to.
 * The cell is lifted slightly so the venue floor (top at local y=0) clears
 * the street slabs (tops at y≈0.12) it now stands on; the entry fade hides
 * the small threshold step. Simulation stays venue-local under the cell root.
 */
export const VENUE_CELL_FRONT_GAP = 1.4
export const VENUE_CELL_Y = 0.3

export function venueCellPlacement(
  entrance: { x: number; z: number },
  size: Pick<VenueBlueprint['size'], 'depth'>,
): { x: number; y: number; z: number } {
  return {
    x: entrance.x,
    y: VENUE_CELL_Y,
    z: entrance.z - size.depth / 2 - VENUE_CELL_FRONT_GAP,
  }
}

/**
 * Street-space wall colliders for a venue shell at its entrance, so the
 * streamed-in preview building is solid while approaching (the entrance gap
 * stays open). Mirrors the shell's front/back/side wall segments.
 */
export function venueShellWorldColliders(
  blueprint: VenueBlueprint,
  entrance: { x: number; z: number },
): WallCollider[] {
  const { width, depth } = blueprint.size
  const placement = venueCellPlacement(entrance, blueprint.size)
  const halfGap = 1.8
  const segments: Array<[number, number, number, number]> = [
    [-width / 2, -depth / 2, width / 2, -depth / 2],
    [-width / 2, -depth / 2, -width / 2, depth / 2],
    [width / 2, -depth / 2, width / 2, depth / 2],
    [-width / 2, depth / 2, -halfGap, depth / 2],
    [halfGap, depth / 2, width / 2, depth / 2],
  ]
  return segments.map(([ax, az, bx, bz]) => ({
    ax: placement.x + ax, az: placement.z + az, bx: placement.x + bx, bz: placement.z + bz, r: 0.16,
  }))
}

export function venueEntryYaw(blueprint: Pick<VenueBlueprint, 'spawn'>, entryYaw?: number | null): number {
  const centre = venueSpawnYaw(blueprint)
  if (entryYaw === undefined || entryYaw === null || !Number.isFinite(entryYaw)) return centre
  const TWO_PI = Math.PI * 2
  let delta = (entryYaw - centre) % TWO_PI
  if (delta > Math.PI) delta -= TWO_PI
  if (delta < -Math.PI) delta += TWO_PI
  return centre + delta * 0.35
}

export function venueDestinationIds(): string[] {
  return VENUE_BLUEPRINTS.map(venue => venue.destinationId)
}

// ── Shared procedural asset factory ─────────────────────────────────────────

// Asset factory lives in venueAssets.ts; re-exported here for compatibility.
export { ASSET_COLLISION_RADIUS, createAssetMesh } from './venueAssets'
import { ASSET_COLLISION_RADIUS, boxMesh, createAssetMesh, cylinderMesh, material, sphereMesh } from './venueAssets'
// ── Venue shell and interactive handles ─────────────────────────────────────

export interface VenueInteractiveHandle {
  key: string
  kind: string
  action: string
  label: string
  service?: WorldServiceId
  activityId?: string
  object: THREE.Object3D
  applyState(state: Record<string, unknown>): void
}

export interface VenueBuild {
  group: THREE.Group
  colliders: WallCollider[]
  interactives: VenueInteractiveHandle[]
  customGroup: THREE.Group
  customMeshes: THREE.Object3D[]
  dispose(): void
}

function wallSegment(colliders: WallCollider[], x1: number, z1: number, x2: number, z2: number) {
  colliders.push({ ax: x1, az: z1, bx: x2, bz: z2, r: 0.16 })
}

function buildShell(blueprint: VenueBlueprint): { group: THREE.Group; colliders: WallCollider[] } {
  const group = new THREE.Group()
  group.name = 'venue-shell'
  const { width, depth, height } = blueprint.size
  const colliders: WallCollider[] = []

  const floor = boxMesh(width, 0.2, depth, material(blueprint.palette.floor, { roughness: 0.9 }), 0, -0.1, 0)
  const ceiling = boxMesh(width, 0.2, depth, material(blueprint.palette.ceiling, { roughness: 0.95 }), 0, height, 0)
  group.add(floor, ceiling)

  const wallMat = material(blueprint.palette.wall, { roughness: 0.92 })
  const thickness = 0.3
  const back = boxMesh(width, height, thickness, wallMat, 0, height / 2, -depth / 2)
  const left = boxMesh(thickness, height, depth, wallMat, -width / 2, height / 2, 0)
  const right = boxMesh(thickness, height, depth, wallMat, width / 2, height / 2, 0)
  const entranceWidth = 3.6
  const frontSide = (width - entranceWidth) / 2
  const frontLeft = boxMesh(frontSide, height, thickness, wallMat, -(entranceWidth / 2 + frontSide / 2), height / 2, depth / 2)
  const frontRight = boxMesh(frontSide, height, thickness, wallMat, entranceWidth / 2 + frontSide / 2, height / 2, depth / 2)
  const lintel = boxMesh(entranceWidth, height - 2.9, thickness, wallMat, 0, 2.9 + (height - 2.9) / 2, depth / 2)
  group.add(back, left, right, frontLeft, frontRight, lintel)

  wallSegment(colliders, -width / 2, -depth / 2, width / 2, -depth / 2)
  wallSegment(colliders, -width / 2, -depth / 2, -width / 2, depth / 2)
  wallSegment(colliders, width / 2, -depth / 2, width / 2, depth / 2)
  wallSegment(colliders, -width / 2, depth / 2, -entranceWidth / 2, depth / 2)
  wallSegment(colliders, entranceWidth / 2, depth / 2, width / 2, depth / 2)

  // Skirting and cornice give the room architectural depth.
  const trim = material(blueprint.palette.accent, { metalness: 0.25, roughness: 0.6 })
  group.add(boxMesh(width - 0.4, 0.12, depth - 0.4, trim, 0, 0.06, 0).translateY(0.01))
  group.add(boxMesh(width - 0.6, 0.1, 0.1, trim, 0, height - 0.2, -depth / 2 + 0.15))
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, -width / 2 + 0.15, height - 0.2, 0))
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, width / 2 - 0.15, height - 0.2, 0))

  return { group, colliders }
}

/**
 * Shell-only venue build for approach previews: floor/ceiling/walls with the
 * entrance gap, positioned by the caller at the street entrance. Cheap enough
 * to stream in while the player is still approaching; the full interior
 * (props/interactives/custom objects) only builds on entry.
 */
export function buildVenueShellPreview(blueprint: VenueBlueprint): { group: THREE.Group; colliders: WallCollider[]; dispose(): void } {
  const { group, colliders } = buildShell(blueprint)
  return {
    group,
    colliders,
    dispose() {
      group.traverse(child => {
        const mesh = child as THREE.Mesh
        if (!mesh.isMesh) return
        mesh.geometry?.dispose()
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
        materials.forEach(entry => entry?.dispose())
      })
      group.clear()
    },
  }
}

function buildInteractive(spec: VenueInteractiveSpec, blueprint: VenueBlueprint): VenueInteractiveHandle {
  const object = createAssetMesh(spec.assetId)
  object.position.set(spec.position.x, 0, spec.position.z)
  object.userData.interactiveKey = spec.key
  object.userData.interactiveKind = spec.kind
  object.userData.interactiveAction = spec.action
  object.userData.interactiveLabel = spec.label
  object.userData.interactiveService = spec.service
  object.userData.activityId = spec.activityId

  if (spec.kind === 'activity') {
    const ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.62, 0.035, 8, 28),
      material(0xe0b96a, { emissive: 0xd8a94a, emissiveIntensity: 0.9, roughness: 0.35 }),
    )
    ring.rotation.x = Math.PI / 2
    ring.position.y = 0.07
    object.add(ring)
    const orb = sphereMesh(0.12, material(0xf6e3b4, { emissive: 0xe8c170, emissiveIntensity: 1.1 }), 0, 2.05, 0, 14)
    orb.name = 'activity-station-marker'
    object.add(orb)
  }

  let light: THREE.PointLight | null = null
  if (spec.kind === 'streetlight') {
    light = new THREE.PointLight(blueprint.palette.light, 8, 12)
    light.position.set(0, 1.7, 0)
    object.add(light)
  }

  const applyState = (state: Record<string, unknown>) => {
    if (spec.kind === 'door') {
      const pivot = object.getObjectByName('door-pivot')
      if (pivot) pivot.rotation.y = state.open ? Math.PI / 2.2 : 0
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial && state.locked) {
          mesh.material.color.offsetHSL(0, 0.1, -0.08)
        }
      })
    } else if (spec.kind === 'streetlight') {
      const on = state.on !== false
      if (light) light.intensity = on ? 8 : 0
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          mesh.material.emissiveIntensity = on ? 0.7 : 0.05
        }
      })
    } else if (spec.kind === 'bench' || spec.kind === 'furniture') {
      const occupied = Boolean(state.occupied)
      object.position.y = occupied ? -0.05 : 0
    } else if (spec.kind === 'environmental_control') {
      const preset = String(state.preset ?? 'day')
      const tint: Record<string, number> = { day: 0xfff2d8, evening: 0xffb877, night: 0x5f7fa8, rain: 0x8aa0b0, clear: 0xffffff }
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          mesh.material.emissive = new THREE.Color(tint[preset] ?? 0xffffff)
          mesh.material.emissiveIntensity = 0.5
        }
      })
    }
  }
  return {
    key: spec.key, kind: spec.kind, action: spec.action, label: spec.label, service: spec.service,
    activityId: spec.activityId, object, applyState,
  }
}

export interface BuildVenueOptions {
  customObjects?: CustomVenueObject[]
}

/**
 * Venue-local colliders (shell walls + prop/interactive point radii) without
 * building any meshes — the same set buildVenueScene emits, for consumers
 * (NPC navigation) that need collision data before/without a built venue.
 */
export function venueLocalColliders(blueprint: VenueBlueprint): WallCollider[] {
  const { width, depth } = blueprint.size
  const entranceWidth = 3.6
  const colliders: WallCollider[] = []
  wallSegment(colliders, -width / 2, -depth / 2, width / 2, -depth / 2)
  wallSegment(colliders, -width / 2, -depth / 2, -width / 2, depth / 2)
  wallSegment(colliders, width / 2, -depth / 2, width / 2, depth / 2)
  wallSegment(colliders, -width / 2, depth / 2, -entranceWidth / 2, depth / 2)
  wallSegment(colliders, entranceWidth / 2, depth / 2, width / 2, depth / 2)
  for (const entry of blueprint.props) {
    const radius = ASSET_COLLISION_RADIUS[entry.assetId] ?? 0
    if (radius > 0) colliders.push({ ax: entry.position.x, az: entry.position.z, bx: entry.position.x, bz: entry.position.z, r: radius })
  }
  for (const spec of blueprint.interactives) {
    const radius = ASSET_COLLISION_RADIUS[spec.assetId] ?? 0
    if (radius > 0 && spec.kind !== 'door') {
      colliders.push({ ax: spec.position.x, az: spec.position.z, bx: spec.position.x, bz: spec.position.z, r: radius })
    }
  }
  return colliders
}

/**
 * Add venue props, consolidating repeated asset ids into InstancedMesh.
 *
 * Each distinct asset id is built once as a prototype; every mesh part of
 * that prototype becomes ONE InstancedMesh with a matrix per placement, so
 * six marble columns or four planters cost the same draw calls as one.
 * Asset ids placed a single time stay plain meshes (no instancing overhead).
 */
function addInstancedProps(group: THREE.Group, props: readonly VenueProp[]): void {
  const byAsset = new Map<string, VenueProp[]>()
  for (const entry of props) {
    const list = byAsset.get(entry.assetId) ?? []
    list.push(entry)
    byAsset.set(entry.assetId, list)
  }
  for (const [assetId, entries] of byAsset) {
    if (entries.length < 2) {
      const entry = entries[0]
      const mesh = createAssetMesh(assetId)
      mesh.position.set(entry.position.x, entry.position.y, entry.position.z)
      mesh.rotation.y = entry.rotationY ?? 0
      mesh.scale.setScalar(entry.scale ?? 1)
      group.add(mesh)
      continue
    }
    const prototype = createAssetMesh(assetId)
    prototype.updateMatrixWorld(true)
    const parts: THREE.Mesh[] = []
    prototype.traverse(child => {
      if ((child as THREE.Mesh).isMesh) parts.push(child as THREE.Mesh)
    })
    const placement = new THREE.Matrix4()
    for (const part of parts) {
      const instanced = new THREE.InstancedMesh(part.geometry, part.material, entries.length)
      instanced.name = `${assetId}:instanced`
      instanced.castShadow = part.castShadow
      instanced.receiveShadow = part.receiveShadow
      // Instance matrices span the whole venue; the part's own bounding
      // sphere no longer describes them, so skip frustum culling here.
      instanced.frustumCulled = false
      entries.forEach((entry, index) => {
        placement.compose(
          new THREE.Vector3(entry.position.x, entry.position.y, entry.position.z),
          new THREE.Quaternion().setFromEuler(new THREE.Euler(0, entry.rotationY ?? 0, 0)),
          new THREE.Vector3(1, 1, 1).multiplyScalar(entry.scale ?? 1),
        )
        placement.multiply(part.matrixWorld)
        instanced.setMatrixAt(index, placement)
      })
      instanced.instanceMatrix.needsUpdate = true
      group.add(instanced)
    }
  }
}

/** Build a complete explorable venue: shell, props, interactives and user objects. */
export function buildVenueScene(blueprint: VenueBlueprint, options: BuildVenueOptions = {}): VenueBuild {
  const group = new THREE.Group()
  group.name = `venue:${blueprint.destinationId}`
  const shell = buildShell(blueprint)
  group.add(shell.group)
  const colliders = [...shell.colliders]

  addInstancedProps(group, blueprint.props)
  for (const entry of blueprint.props) {
    const radius = ASSET_COLLISION_RADIUS[entry.assetId] ?? 0
    if (radius > 0) colliders.push({ ax: entry.position.x, az: entry.position.z, bx: entry.position.x, bz: entry.position.z, r: radius })
  }

  const interactives = blueprint.interactives.map(spec => {
    const handle = buildInteractive(spec, blueprint)
    group.add(handle.object)
    const radius = ASSET_COLLISION_RADIUS[spec.assetId] ?? 0
    if (radius > 0 && spec.kind !== 'door') {
      colliders.push({ ax: spec.position.x, az: spec.position.z, bx: spec.position.x, bz: spec.position.z, r: radius })
    }
    return handle
  })

  const customGroup = new THREE.Group()
  customGroup.name = 'venue-custom-objects'
  group.add(customGroup)
  const customMeshes: THREE.Object3D[] = []
  for (const entry of options.customObjects ?? []) {
    const mesh = createAssetMesh(entry.assetId)
    mesh.position.set(entry.position.x, entry.position.y, entry.position.z)
    mesh.rotation.set(entry.rotation.x, entry.rotation.y, entry.rotation.z)
    mesh.scale.set(entry.scale.x, entry.scale.y, entry.scale.z)
    mesh.userData.customObjectId = entry.id
    mesh.userData.selectable = true
    if (entry.group) mesh.userData.groupId = entry.group
    customGroup.add(mesh)
    customMeshes.push(mesh)
  }

  return {
    group,
    colliders,
    interactives,
    customGroup,
    customMeshes,
    dispose() {
      group.traverse(child => {
        const mesh = child as THREE.Mesh
        if (!mesh.isMesh) return
        mesh.geometry?.dispose()
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
        materials.forEach(entry => entry?.dispose())
      })
      group.clear()
    },
  }
}

/** A small preview thumbnail mesh for the destination card. */
export function createVenuePreview(blueprint: VenueBlueprint): THREE.Group {
  const group = new THREE.Group()
  const floor = boxMesh(6, 0.1, 4, material(blueprint.palette.floor), 0, -0.05, 0)
  const back = boxMesh(6, 2.4, 0.1, material(blueprint.palette.wall), 0, 1.2, -2)
  group.add(floor, back)
  const accent = createAssetMesh(blueprint.props[0]?.assetId ?? 'sofa-modern')
  accent.position.set(0, 0, 0)
  accent.scale.setScalar(0.8)
  group.add(accent)
  return group
}
