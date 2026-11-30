import * as THREE from 'three'
import { resolveCollisions, type WallCollider } from './collision'
import { pointInPolygon, type Portal, type SpatialRoom } from './portal'

export interface NpcDialogueEntry {
  reply: string
  activity?: string
  hour?: number
  at?: string
}

export interface NpcPresence {
  npc_id: string
  name: string
  role: string
  color: string
  room_id: string
  activity: string
  dialogue: string
  enabled: boolean
  target: [number, number, number]
  history?: NpcDialogueEntry[]
}

export interface NpcSpawnContext {
  rooms?: readonly SpatialRoom[]
  portals?: readonly Portal[]
  colliders?: readonly WallCollider[]
}

export interface NpcLayer {
  group: THREE.Group
  update(dt: number, elapsed: number): void
  updatePresences(
    presences: readonly NpcPresence[],
    colliders?: readonly WallCollider[],
    rooms?: readonly SpatialRoom[],
    portals?: readonly Portal[],
  ): void
  dispose(): void
}

interface NpcEntry {
  presence: NpcPresence
  target: THREE.Vector3
  mesh: THREE.Group
  phase: number
  outfitMaterial: THREE.MeshStandardMaterial
  badgeMaterial: THREE.MeshStandardMaterial
}

const NPC_RADIUS = 0.25

function disposeTree(group: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>()
  const materials = new Set<THREE.Material>()
  group.traverse(object => {
    const item = object as THREE.Mesh
    if (item.geometry) geometries.add(item.geometry)
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => materials.add(value))
    else if (material) materials.add(material)
  })
  geometries.forEach(geometry => geometry.dispose())
  materials.forEach(material => material.dispose())
}

export function resolveNpcSpawn(presence: NpcPresence, context: NpcSpawnContext = {}): THREE.Vector3 {
  const rooms = context.rooms ?? []
  const colliders = context.colliders ?? []
  const portals = context.portals ?? []
  const room = rooms.find(candidate => candidate.room_id === presence.room_id)
  const offsetX = Number(presence.target?.[0])
  const offsetY = Number(presence.target?.[1])
  const offsetZ = Number(presence.target?.[2])
  const x = (room?.center?.x ?? 0) + (Number.isFinite(offsetX) ? offsetX : 0)
  const z = (room?.center?.z ?? 0) + (Number.isFinite(offsetZ) ? offsetZ : 0)
  const y = Number.isFinite(offsetY) ? offsetY : room?.elevation ?? 0
  const target = new THREE.Vector3(x, y, z)
  if (room?.polygon?.length && !pointInPolygon(x, z, room.polygon)) {
    target.x = room.center.x
    target.z = room.center.z
  }
  resolveCollisions(target, colliders, NPC_RADIUS)
  for (const portal of portals) {
    if (portal.walkable === false) continue
    const tangentX = Number(portal.tangent?.x)
    const tangentZ = Number(portal.tangent?.z)
    const normalX = Number(portal.normal?.x)
    const normalZ = Number(portal.normal?.z)
    if (![tangentX, tangentZ, normalX, normalZ].every(Number.isFinite)) continue
    const dx = target.x - portal.center.x
    const dz = target.z - portal.center.z
    const along = Math.abs(dx * tangentX + dz * tangentZ)
    const across = Math.abs(dx * normalX + dz * normalZ)
    if (along > (portal.halfWidth || 0) + NPC_RADIUS || across > 0.45) continue
    for (const sign of [1, -1]) {
      const candidate = target.clone()
      candidate.x += normalX * sign * 0.6
      candidate.z += normalZ * sign * 0.6
      if (!room?.polygon?.length || pointInPolygon(candidate.x, candidate.z, room.polygon)) {
        resolveCollisions(candidate, colliders, NPC_RADIUS)
        if (!room?.polygon?.length || pointInPolygon(candidate.x, candidate.z, room.polygon)) {
          target.copy(candidate)
          break
        }
      }
    }
  }
  return target
}

function buildEntry(
  presence: NpcPresence,
  context: NpcSpawnContext,
): NpcEntry {
  const color = new THREE.Color(presence.color || '#6fbf73')
  const outfitMaterial = new THREE.MeshStandardMaterial({ color, roughness: 0.75 })
  const skin = new THREE.MeshStandardMaterial({ color: 0xe7bb95, roughness: 0.9 })
  const badgeMaterial = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.4 })
  const target = resolveNpcSpawn(presence, context)
  const npc = new THREE.Group()
  npc.name = `npc-${presence.npc_id}`
  npc.position.copy(target)
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.4, 4, 10), outfitMaterial)
  torso.position.y = 0.95
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), skin)
  head.position.y = 1.46
  npc.add(torso, head)
  const arms: THREE.Mesh[] = []
  const legs: THREE.Mesh[] = []
  for (const side of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.36, 4, 8), skin)
    arm.position.set(side * 0.25, 1, 0)
    const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.42, 4, 8), outfitMaterial)
    leg.position.set(side * 0.1, 0.38, 0)
    arms.push(arm)
    legs.push(leg)
    npc.add(arm, leg)
  }
  const badge = new THREE.Mesh(new THREE.SphereGeometry(0.05, 10, 8), badgeMaterial)
  badge.position.set(0, 1.72, 0)
  npc.add(badge)
  npc.traverse(object => {
    object.userData.npcId = presence.npc_id
    object.castShadow = true
    object.receiveShadow = true
  })
  return { presence, target, mesh: npc, phase: Math.random() * Math.PI * 2, outfitMaterial, badgeMaterial }
}

export function createNpcLayer(
  presences: readonly NpcPresence[],
  colliders: readonly WallCollider[] = [],
  rooms: readonly SpatialRoom[] = [],
  portals: readonly Portal[] = [],
): NpcLayer {
  const group = new THREE.Group()
  group.name = 'world-inhabitants'
  const entries = new Map<string, NpcEntry>()
  let activeContext: NpcSpawnContext = { colliders, rooms, portals }

  const updatePresences = (
    next: readonly NpcPresence[],
    nextColliders: readonly WallCollider[] = activeContext.colliders ?? [],
    nextRooms: readonly SpatialRoom[] = activeContext.rooms ?? [],
    nextPortals: readonly Portal[] = activeContext.portals ?? [],
  ) => {
    activeContext = { colliders: nextColliders, rooms: nextRooms, portals: nextPortals }
    const seen = new Set<string>()
    for (const presence of next) {
      if (!presence.enabled) continue
      seen.add(presence.npc_id)
      const existing = entries.get(presence.npc_id)
      if (existing) {
        const target = resolveNpcSpawn(presence, activeContext)
        const roomChanged = existing.presence.room_id !== presence.room_id
        existing.presence = presence
        existing.target.copy(target)
        if (roomChanged) existing.mesh.position.copy(target)
        const color = new THREE.Color(presence.color || '#6fbf73')
        existing.outfitMaterial.color.copy(color)
        existing.badgeMaterial.color.copy(color)
        existing.badgeMaterial.emissive.copy(color)
        continue
      }
      const entry = buildEntry(presence, activeContext)
      entries.set(presence.npc_id, entry)
      group.add(entry.mesh)
    }
    for (const [npcId, entry] of entries) {
      if (seen.has(npcId)) continue
      group.remove(entry.mesh)
      disposeTree(entry.mesh)
      entries.delete(npcId)
    }
  }

  updatePresences(presences, colliders, rooms, portals)

  return {
    group,
    update(dt, elapsed) {
      const safeDt = Number.isFinite(dt) ? Math.max(0, Math.min(0.1, dt)) : 0
      for (const entry of entries.values()) {
        const dx = entry.target.x - entry.mesh.position.x
        const dz = entry.target.z - entry.mesh.position.z
        const distance = Math.hypot(dx, dz)
        if (distance > 0.05) {
          const step = Math.min(distance, safeDt * 0.65)
          const candidate = new THREE.Vector3(
            entry.mesh.position.x + (dx / distance) * step,
            entry.target.y,
            entry.mesh.position.z + (dz / distance) * step,
          )
          resolveCollisions(candidate, activeContext.colliders ?? [], NPC_RADIUS)
          entry.mesh.position.x = candidate.x
          entry.mesh.position.z = candidate.z
          entry.mesh.rotation.y = Math.atan2(dx, dz)
          entry.mesh.position.y = entry.target.y + Math.abs(Math.sin(elapsed * 6 + entry.phase)) * 0.035
        } else {
          entry.mesh.position.x = entry.target.x
          entry.mesh.position.z = entry.target.z
          entry.mesh.position.y = entry.target.y + Math.sin(elapsed * 1.6 + entry.phase) * 0.004
        }
      }
    },
    updatePresences,
    dispose: () => {
      disposeTree(group)
      group.clear()
    },
  }
}
