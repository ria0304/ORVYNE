import * as THREE from 'three'
import type { WallCollider } from './collision'
import { deriveSpatialModel, type Portal, type SpatialModel, type SpatialRoom, type WallHole } from './portal'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

export enum SceneType {
  ACTUAL_BATISSE = 'actual_batisse',
  GEOMETRY_DERIVED = 'geometry_derived',
  PLACEHOLDER = 'placeholder',
}

const mat = (color: number) => new THREE.MeshStandardMaterial({ color })

export function wallHolesFor(spatial: SpatialModel, floorId: string, wallId: string): WallHole[] {
  const scoped = spatial.wallHoles.get(`${floorId}:${wallId}`) ?? []
  const legacy = spatial.wallHoles.get(wallId) ?? []
  if (!legacy.length) return scoped
  const seen = new Set(scoped)
  return [...scoped, ...legacy.filter(hole => !seen.has(hole))]
}

function baseRoom(group: THREE.Group, w = 10, d = 10) {
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), mat(0x2a2e37))
  floor.rotation.x = -Math.PI / 2
  group.add(floor)
}

export function createPlaceholderScene(): THREE.Group {
  const group = new THREE.Group()
  baseRoom(group)
  const wall = new THREE.Mesh(new THREE.BoxGeometry(10, 3, 0.3), mat(0x3d4a5e))
  wall.position.set(0, 1.5, -5)
  group.add(wall)
  const sphere = new THREE.Mesh(new THREE.SphereGeometry(0.5, 16, 16), mat(0x6b7280))
  sphere.position.set(0, 0.5, 0)
  group.add(sphere)
  return group
}

const ROOM_COLORS: Record<string, number> = {
  bedroom: 0x6b5b7b, living: 0x7a6a55, kitchen: 0x5f7a73, bathroom: 0x5b7a8a, dining: 0x7a5f55,
  hallway: 0x66625a, balcony: 0x5a7a5a, office: 0x5a6a7a, closet: 0x7a5a6a, other: 0x6b6f78,
}

type PlanPoint = [number, number]

export function geometryWithExteriorExit(geometry: any): any | null {
  if (!geometry || geometry.units !== 'm' || !Array.isArray(geometry.floors)) return null
  const copy = JSON.parse(JSON.stringify(geometry))
  if (copy.floors.some((floor: any) => (floor.openings ?? []).some((o: any) => o.type === 'exterior-exit'))) return copy
  const candidates: Array<{ floor: any; wall: any; length: number; offset: number; z: number }> = []
  for (const floor of copy.floors) {
    if (Math.abs(Number(floor.elevation) || 0) > 0.05) continue
    for (const wall of floor.walls ?? []) {
      if (wall.exterior !== true || !Array.isArray(wall.start) || !Array.isArray(wall.end)) continue
      const dx = Number(wall.end[0]) - Number(wall.start[0]), dz = Number(wall.end[1]) - Number(wall.start[1])
      const length = Math.hypot(dx, dz)
      if (!Number.isFinite(length) || length < 1.8) continue
      const z = (Number(wall.start[1]) + Number(wall.end[1])) / 2
      const offset = length / 2
      const clear = (floor.openings ?? []).every((opening: any) => {
        if (String(opening.wall_id ?? '') !== String(wall.id)) return true
        const center = Number(opening.offset)
        return !Number.isFinite(center) || Math.abs(center - offset) > (Number(opening.width) || 0) / 2 + 0.8
      })
      if (clear) candidates.push({ floor, wall, length, offset, z })
    }
  }
  candidates.sort((a, b) => b.z - a.z || b.length - a.length)
  const candidate = candidates[0]
  if (!candidate) return copy
  candidate.floor.openings = candidate.floor.openings ?? []
  candidate.floor.openings.push({
    id: 'orvyne-exterior-exit', type: 'exterior-exit', wall_id: String(candidate.wall.id),
    offset: candidate.offset, width: Math.min(1.5, candidate.length - 0.4), height: 2.2,
    sill_height: 0, needs_review: false,
  })
  return copy
}

/**
 * Build a walkable home from BATISSE's validated geometry (FloorPlanGeometry).
 * Plan (x, y) maps to world (x, z); metres. Walls are split around doors and
 * windows so rooms are actually connected. Returns null when the geometry is
 * not in metres (scale not yet confirmed), because the dimensions would be wrong.
 */
function wallColorMaterial(wall: any) {
  if (wall.color) {
    const hex = String(wall.color).replace('#', '')
    const rgb = parseInt(hex, 16)
    if (!isNaN(rgb)) return new THREE.MeshStandardMaterial({ color: rgb })
  }
  if (wall.material) {
    const m = wall.material.toLowerCase()
    if (m === 'wood') return new THREE.MeshStandardMaterial({ color: 0x8b4513, roughness: 0.9, metalness: 0.3 })
    if (m === 'stone') return new THREE.MeshStandardMaterial({ color: 0x2c3e50, roughness: 0.95, metalness: 0.1 })
    if (m === 'concrete') return new THREE.MeshStandardMaterial({ color: 0x95a5a6, roughness: 0.85, metalness: 0.05 })
    if (m === 'brick') return new THREE.MeshStandardMaterial({ color: 0xa0522d, roughness: 0.9, metalness: 0.2 })
    if (m === 'metal') return new THREE.MeshStandardMaterial({ color: 0x7f8c8d, roughness: 0.5, metalness: 0.8 })
    if (m === 'glass') return new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0.7, metalness: 0.0 })
    if (m === 'fabric') return new THREE.MeshStandardMaterial({ color: 0xf0e68c, roughness: 0.7, metalness: 0.1 })
    if (m === 'default') return new THREE.MeshStandardMaterial({ color: 0xd9d4cb, roughness: 0.85, metalness: 0.05 })
  }
  return new THREE.MeshStandardMaterial({ color: 0xd9d4cb, roughness: 0.85, metalness: 0.05 })
}

export function createHomeFromGeometry(geometry: any): {
  group: THREE.Group
  rooms: SpatialRoom[]
  colliders: WallCollider[]
  portals: Portal[]
  graph: Record<string, string[]>
  exteriorExit: Portal | null
} | null {
  const prepared = geometryWithExteriorExit(geometry)
  if (!prepared) return null
  const spatial = deriveSpatialModel(prepared)
  if (!spatial || !spatial.rooms.length) return null
  const group = new THREE.Group()
  const glassMat = new THREE.MeshStandardMaterial({ color: 0x9bd1ff, transparent: true, opacity: 0.35 })
  const windowRooms = new Map<string, string[]>()
  for (const portal of spatial.portals) {
    if (portal.kind === 'window') windowRooms.set(portal.sourceId, portal.roomIds)
  }

  for (const floor of prepared.floors) {
    const y0 = Number(floor.elevation) || 0
    const wallH = Number(floor.wall_height) || 2.7

    for (const room of floor.rooms ?? []) {
      const pts: PlanPoint[] = (room.polygon ?? []).map((p: any) => [Number(p[0]), Number(p[1])] as PlanPoint)
      if (pts.length < 3) continue
      const shape = new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x, -y)))
      const floorMesh = new THREE.Mesh(
        new THREE.ShapeGeometry(shape),
        new THREE.MeshStandardMaterial({ color: room.color ? parseInt(String(room.color).replace('#', ''), 16) : ROOM_COLORS[room.room_type] ?? ROOM_COLORS.other, side: THREE.DoubleSide }),
      )
      floorMesh.rotation.x = -Math.PI / 2
      floorMesh.position.y = y0 + 0.01
      floorMesh.receiveShadow = true
      group.add(floorMesh)
    }

    for (const wall of floor.walls ?? []) {
      const [sx, sy] = wall.start, [ex, ey] = wall.end
      const len = Math.hypot(ex - sx, ey - sy)
      if (len < 1e-6) continue
      const ang = -Math.atan2(ey - sy, ex - sx)
      const th = Number(wall.thickness) || 0.15
      const h = Number(wall.height) || wallH
      const wMat = wallColorMaterial(wall)
      const piece = (a: number, b: number, bottom: number, top: number) => {
        if (b - a < 0.01 || top - bottom < 0.01) return
        const m = new THREE.Mesh(new THREE.BoxGeometry(b - a, top - bottom, th), wMat)
        const t = (a + b) / 2 / len
        m.position.set(sx + (ex - sx) * t, y0 + (bottom + top) / 2, sy + (ey - sy) * t)
        m.rotation.y = ang
        m.castShadow = true
        m.receiveShadow = true
        group.add(m)
      }
      const holes = [...wallHolesFor(spatial, String(floor.id ?? `floor-${floor.level ?? 0}`), String(wall.id))]
        .sort((p, q) => p.from - q.from)
      let cursor = 0
      for (const hole of holes) {
        piece(cursor, hole.from, 0, h)
        if (hole.sill > 0.01) piece(hole.from, hole.to, 0, hole.sill)
        piece(hole.from, hole.to, hole.top, h)
        if (hole.kind === 'window' && hole.to - hole.from > 0.01) {
          const paneHeight = Math.max(0.05, hole.top - hole.sill)
          const pane = new THREE.Mesh(new THREE.BoxGeometry(hole.to - hole.from, paneHeight, 0.03), glassMat)
          const t = (hole.from + hole.to) / 2 / len
          pane.position.set(sx + (ex - sx) * t, y0 + hole.sill + paneHeight / 2, sy + (ey - sy) * t)
          pane.rotation.y = ang
          group.add(pane)
        }
        if (hole.kind === 'exterior-exit') {
          const frameMat = mat(0x8b7355)
          const frame = (width: number, height: number, offset: number, y: number) => {
            const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, th * 1.4), frameMat)
            const t = offset / len
            mesh.position.set(sx + (ex - sx) * t, y0 + y, sy + (ey - sy) * t)
            mesh.rotation.y = ang
            mesh.castShadow = true
            group.add(mesh)
          }
          frame(0.1, hole.top, hole.from + 0.05, hole.top / 2)
          frame(0.1, hole.top, hole.to - 0.05, hole.top / 2)
          frame(hole.to - hole.from, 0.1, (hole.from + hole.to) / 2, hole.top - 0.05)
        }
        cursor = Math.max(cursor, hole.to)
      }
      piece(cursor, len, 0, h)
    }
  }

  return {
    group, rooms: spatial.rooms, colliders: spatial.colliders, portals: spatial.portals, graph: spatial.graph,
    exteriorExit: spatial.portals.find(portal => portal.externalNodeId === 'district:entry') ?? null,
  }
}

export async function loadActualBatisseGLB(glbBase64: string): Promise<THREE.Group | null> {
  if (!glbBase64) return null
  let url = ''
  try {
    const bytes = Uint8Array.from(atob(glbBase64), c => c.charCodeAt(0))
    url = URL.createObjectURL(new Blob([bytes], { type: 'model/gltf-binary' }))
    const gltf = await new GLTFLoader().loadAsync(url)
    return gltf.scene
  } catch (e) {
    console.error('Failed to load BATISSE GLB:', e)
    return null
  } finally {
    if (url) URL.revokeObjectURL(url)
  }
}

/** Where the player should start so the home is in front of them. */
export function spawnFor(model: THREE.Object3D | null): THREE.Vector3 {
  if (!model) return new THREE.Vector3(0, 0, 8)
  const box = new THREE.Box3().setFromObject(model)
  if (box.isEmpty()) return new THREE.Vector3(0, 0, 8)
  const c = box.getCenter(new THREE.Vector3())
  return new THREE.Vector3(c.x, 0, box.max.z + 3)
}

export function disposeObject(obj: THREE.Object3D) {
  obj.traverse(o => {
    const m = o as THREE.Mesh
    if (m.geometry) m.geometry.dispose()
    const material = m.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(x => x.dispose())
    else material?.dispose()
  })
}
