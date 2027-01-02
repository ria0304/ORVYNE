import * as THREE from 'three'
import type { SpatialRoom } from './portal'
import { isCraftingStationType, stationForFurniture, type FurnitureItem, type StationKind } from './furniture'

export type ResourceId = 'wood' | 'stone' | 'herb' | 'fabric' | 'wire' | 'crystal' | 'clay'

export interface ResourceDefinition {
  id: ResourceId
  name: string
  category: 'natural' | 'household' | 'workshop'
  icon: string
  color: number
  stackLimit: number
  respawnSeconds: number
  yield: number
  description: string
}

export const RESOURCE_DEFINITIONS: Record<ResourceId, ResourceDefinition> = {
  wood: { id: 'wood', name: 'Forest wood', category: 'natural', icon: '🪵', color: 0x8b5a2b, stackLimit: 99, respawnSeconds: 90, yield: 2, description: 'A small bundle of clean timber.' },
  stone: { id: 'stone', name: 'River stone', category: 'natural', icon: '🪨', color: 0x8c929c, stackLimit: 99, respawnSeconds: 120, yield: 2, description: 'Smooth stones for sturdy builds.' },
  herb: { id: 'herb', name: 'Garden herb', category: 'natural', icon: '🌿', color: 0x4caf50, stackLimit: 99, respawnSeconds: 60, yield: 3, description: 'Fragrant herbs from a garden pot.' },
  fabric: { id: 'fabric', name: 'Recycled fabric', category: 'household', icon: '🧵', color: 0xd9827a, stackLimit: 99, respawnSeconds: 150, yield: 2, description: 'Clean offcuts saved from household projects.' },
  wire: { id: 'wire', name: 'Copper wire', category: 'workshop', icon: '🔌', color: 0xc87a3d, stackLimit: 99, respawnSeconds: 180, yield: 1, description: 'A short length of insulated copper wire.' },
  crystal: { id: 'crystal', name: 'Sun crystal', category: 'workshop', icon: '💎', color: 0x7dd3fc, stackLimit: 50, respawnSeconds: 240, yield: 1, description: 'A bright decorative crystal.' },
  clay: { id: 'clay', name: 'Pottery clay', category: 'household', icon: '🧱', color: 0xb98b6b, stackLimit: 99, respawnSeconds: 120, yield: 2, description: 'Soft clay ready for shaping.' },
}

export interface ResourceNodePayload {
  nodeId: string
  resourceId: ResourceId
  roomId: string
  positionX: number
  positionY: number
  positionZ: number
}

export interface CraftingStationPayload {
  stationId: string
  station: StationKind
  roomId: string
  positionX: number
  positionY: number
  positionZ: number
}

export interface ResourceNode {
  node_id: string
  resource_id: ResourceId
  room_id: string
  position: { x: number; y: number; z: number }
  available: boolean
  ready_at: string | null
  seconds_remaining: number
  generation: number
}

export interface CraftingStation {
  station_id: string
  station: StationKind
  room_id: string
  position: { x: number; y: number; z: number }
}

export interface CraftingRecipe {
  id: string
  name: string
  station: StationKind
  inputs: Array<{ item_id: string; quantity: number }>
  output: { item_id: string; label: string; quantity: number }
  duration_seconds: number
  unlocked: boolean
  unlock: Record<string, number>
  description: string
}

export interface CraftingJob {
  job_id: string
  recipe_id: string
  station_id: string
  status: 'running' | 'completed' | 'cancelled'
  output: { item_id: string; quantity: number }
  inputs: Record<string, number>
  started_at: string | null
  ready_at: string | null
  seconds_remaining: number
  finished_at: string | null
}

export interface CraftingProgression {
  resources_collected: number
  items_crafted: number
  xp: number
  level: number
  recipes_discovered: string[]
}

export interface CraftingCatalogue {
  resources: Array<{
    id: ResourceId
    name: string
    category: ResourceDefinition['category']
    icon: string
    description: string
    stack_limit: number
    respawn_seconds: number
    yield: number
  }>
  recipes: CraftingRecipe[]
  stations: Array<{ id: StationKind; label: string }>
}

export interface InventoryEntry {
  id: string
  label: string
  icon: string
  category: string
  quantity: number
  placeable: boolean
  source: string | null
  metadata?: Record<string, string>
}

export interface CraftingState {
  success: boolean
  progression: CraftingProgression
  catalog: CraftingCatalogue
  nodes: ResourceNode[]
  stations: CraftingStation[]
  jobs: CraftingJob[]
  inventory: { slots: Array<InventoryEntry | null>; storage: Array<InventoryEntry | null> }
}

interface ResourceRoomRule {
  keywords: string[]
  resources: Array<[ResourceId, [number, number]]>
}

const RESOURCE_ROOM_RULES: ResourceRoomRule[] = [
  { keywords: ['kitchen', 'cook'], resources: [['clay', [1.4, -1.6]], ['herb', [-1.6, -1.4]]] },
  { keywords: ['living', 'sitting'], resources: [['fabric', [2.2, 1.4]], ['wood', [-2.2, 1.5]]] },
  { keywords: ['bed'], resources: [['fabric', [-2.2, -1.6]]] },
  { keywords: ['bath'], resources: [['crystal', [1.5, -1.5]]] },
  { keywords: ['wardrobe', 'closet', 'fitting', 'tryon', 'try-on'], resources: [['fabric', [2, -1.4]]] },
  { keywords: ['jewel', 'studio', 'boutique'], resources: [['crystal', [2.1, 1.4]], ['wire', [-2.1, 1.4]]] },
  { keywords: ['balcony', 'garden', 'outdoor'], resources: [['herb', [1.8, 1.2]], ['stone', [-1.8, 1.2]]] },
  { keywords: ['office', 'study'], resources: [['wire', [1.6, 1.6]]] },
]

export function buildResourceNodePayloads(rooms: SpatialRoom[]): ResourceNodePayload[] {
  const out: ResourceNodePayload[] = []
  const seen = new Set<string>()
  rooms.forEach((room, index) => {
    const roomId = String(room.room_id ?? index)
    const name = `${room.room_name ?? ''} ${room.room_function ?? ''}`.toLowerCase()
    const center = room.center
    const [ox, oz] = center ? [center.x, center.z] : [0, 0]
    const rules = RESOURCE_ROOM_RULES.filter(rule => rule.keywords.some(keyword => name.includes(keyword)))
    const defaultRule: ResourceRoomRule = { keywords: ['default'], resources: [['stone', [1.5, 1.5]]] }
    const matched = rules.length ? rules : [defaultRule]
    for (const rule of matched) {
      for (const [resourceId, [dx, dz]] of rule.resources) {
        const nodeId = `node-${roomId}-${resourceId}-${out.length}`
        if (seen.has(nodeId)) continue
        seen.add(nodeId)
        out.push({
          nodeId,
          resourceId,
          roomId,
          positionX: Number((ox + dx).toFixed(3)),
          positionY: 0.28,
          positionZ: Number((oz + dz).toFixed(3)),
        })
      }
    }
  })
  return out.slice(0, 40)
}

export function buildCraftingStationPayloads(items: FurnitureItem[]): CraftingStationPayload[] {
  const out: CraftingStationPayload[] = []
  for (const item of items) {
    if (!isCraftingStationType(item.type)) continue
    const station = stationForFurniture(item)
    if (!station) continue
    out.push({
      stationId: item.id,
      station: station.kind,
      roomId: item.roomId,
      positionX: Number(item.mesh.position.x.toFixed(3)),
      positionY: Number(item.mesh.position.y.toFixed(3)),
      positionZ: Number(item.mesh.position.z.toFixed(3)),
    })
  }
  return out.slice(0, 20)
}

export function createResourceNodeMesh(node: ResourceNode): THREE.Group {
  const definition = RESOURCE_DEFINITIONS[node.resource_id] ?? RESOURCE_DEFINITIONS.stone
  const group = new THREE.Group()
  group.position.set(node.position.x, node.position.y, node.position.z)
  group.userData.resourceNodeId = node.node_id

  const base = new THREE.Mesh(
    new THREE.CylinderGeometry(0.42, 0.52, 0.16, 6),
    new THREE.MeshStandardMaterial({ color: 0x6b6258, roughness: 0.9 }),
  )
  base.position.y = -0.2
  base.castShadow = true
  base.receiveShadow = true
  group.add(base)

  const material = new THREE.MeshStandardMaterial({
    color: definition.color,
    roughness: 0.72,
    emissive: 0x000000,
  })
  let geometry: THREE.BufferGeometry
  if (node.resource_id === 'crystal') geometry = new THREE.OctahedronGeometry(0.34, 0)
  else if (node.resource_id === 'herb') geometry = new THREE.ConeGeometry(0.32, 0.7, 5)
  else if (node.resource_id === 'fabric') geometry = new THREE.IcosahedronGeometry(0.32, 0)
  else if (node.resource_id === 'wood') geometry = new THREE.CylinderGeometry(0.14, 0.18, 0.72, 5)
  else geometry = new THREE.DodecahedronGeometry(0.32, 0)

  const resource = new THREE.Mesh(geometry, material)
  resource.position.y = 0.22
  resource.castShadow = true
  resource.userData.resourceNodeId = node.node_id
  group.add(resource)

  const halo = new THREE.Mesh(
    new THREE.RingGeometry(0.5, 0.62, 16),
    new THREE.MeshBasicMaterial({ color: 0x9ae6b4, transparent: true, opacity: 0.55, side: THREE.DoubleSide }),
  )
  halo.rotation.x = -Math.PI / 2
  halo.position.y = -0.1
  halo.visible = node.available
  halo.userData.resourceNodeId = node.node_id
  group.add(halo)
  group.userData.resourceAvailable = node.available
  return group
}

export function updateResourceNodeMesh(group: THREE.Group, node: ResourceNode): void {
  group.userData.resourceAvailable = node.available
  group.traverse(object => {
    if (object.userData.resourceNodeId !== node.node_id) return
    const mesh = object as THREE.Mesh
    if (mesh.geometry instanceof THREE.RingGeometry) {
      mesh.visible = node.available
      return
    }
    const material = mesh.material as THREE.MeshStandardMaterial | undefined
    if (!material?.emissive) return
    material.emissive.setHex(node.available ? 0x16351f : 0x000000)
    material.opacity = node.available ? 1 : 0.45
    material.transparent = !node.available
  })
}

export function nearestResourceNode(position: THREE.Vector3, nodes: ResourceNode[], maxDistance = 3.4): ResourceNode | null {
  let best: ResourceNode | null = null
  let bestDistance = maxDistance
  for (const node of nodes) {
    if (!node.available) continue
    const distance = Math.hypot(node.position.x - position.x, node.position.z - position.z)
    if (distance <= bestDistance) {
      best = node
      bestDistance = distance
    }
  }
  return best
}

export function nearestCraftingStation(position: THREE.Vector3, stations: CraftingStation[], maxDistance = 3.4): { station: CraftingStation; distance: number } | null {
  let best: { station: CraftingStation; distance: number } | null = null
  for (const station of stations) {
    const distance = Math.hypot(station.position.x - position.x, station.position.z - position.z)
    if (distance <= maxDistance && (!best || distance < best.distance)) best = { station, distance }
  }
  return best
}

export function resourceLabel(resourceId: ResourceId): string {
  return RESOURCE_DEFINITIONS[resourceId]?.name ?? resourceId
}

export function formatSeconds(seconds: number): string {
  if (seconds <= 0) return 'Ready'
  if (seconds < 60) return `${Math.ceil(seconds)}s`
  return `${Math.ceil(seconds / 60)}m ${Math.ceil(seconds % 60)}s`
}

export function createRequestId(prefix: string): string {
  const random = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`
  return `${prefix}-${random}`.slice(0, 120)
}

export function emptyCraftingState(): CraftingState {
  return {
    success: true,
    progression: { resources_collected: 0, items_crafted: 0, xp: 0, level: 1, recipes_discovered: [] },
    catalog: { resources: [], recipes: [], stations: [] },
    nodes: [],
    stations: [],
    jobs: [],
    inventory: { slots: [], storage: [] },
  }
}
