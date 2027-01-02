/**
 * BuildingModel — procedural 3D reconstruction from the shared geometry model.
 *
 * Coordinate convention (consistent with the 2D editor):
 * - X: horizontal, right
 * - Z: horizontal, depth (plan +Y maps to 3D +Z)
 * - Y: vertical, up
 *
 * Walls are built as segmented extrusions: each wall is split at opening
 * positions so that doors and windows become actual geometric voids in the
 * wall solid, not decals applied on top.
 */

import * as THREE from 'three'
import { useMemo } from 'react'
import type { FloorPlanGeometry, Wall, Opening, Room, Stair } from '../api/types'
import { wallMaterial, floorMaterial, openingMaterial, slabMaterial, withSurfaceVariation } from './materials'
import { dist, wallNormal, normalize } from '../utils/geometry'
import { type EditorState } from '../store/useGeometryEditor'

type Selection = EditorState['selectedElement']

const HIGHLIGHT_COLOR = 0x2c5f7c

const EPS = 1e-4

/**
 * Split a wall into segments at each opening position.
 * Returns segments as [{start, end}, ...] covering the full wall minus openings.
 */
function segmentWall(wall: Wall, openings: Opening[]): { start: [number, number]; end: [number, number] }[] {
  const segLen = dist(wall.start, wall.end)
  if (segLen < EPS) return []

  const dir: [number, number] = normalize([
    (wall.end[0] - wall.start[0]) / segLen,
    (wall.end[1] - wall.start[1]) / segLen,
  ])

  const intervals: { start: number; end: number }[] = []
  const wallOpenings = openings.filter((o) => o.wall_id === wall.id)
  for (const op of wallOpenings) {
    const offset = (op.position[0] - wall.start[0]) * dir[0] + (op.position[1] - wall.start[1]) * dir[1]
    const half = op.width / 2
    intervals.push({ start: Math.max(0, offset - half), end: Math.min(segLen, offset + half) })
  }

  intervals.sort((a, b) => a.start - b.start)
  const merged: { start: number; end: number }[] = []
  for (const iv of intervals) {
    const last = merged[merged.length - 1]
    if (last && iv.start <= last.end + EPS) {
      last.end = Math.max(last.end, iv.end)
    } else {
      merged.push({ ...iv })
    }
  }

  const segments: { start: [number, number]; end: [number, number] }[] = []
  let cursor = 0
  for (const iv of merged) {
    if (iv.start > cursor + EPS) {
      segments.push({
        start: [wall.start[0] + dir[0] * cursor, wall.start[1] + dir[1] * cursor],
        end: [wall.start[0] + dir[0] * iv.start, wall.start[1] + dir[1] * iv.start],
      })
    }
    cursor = iv.end
  }
  if (cursor < segLen - EPS) {
    segments.push({
      start: [wall.start[0] + dir[0] * cursor, wall.start[1] + dir[1] * cursor],
      end: wall.end,
    })
  }

  return segments
}

function buildWallMesh(wall: Wall, wallHeight: number, openings: Opening[]): THREE.Mesh[] {
  const segments = segmentWall(wall, openings)
  const meshes: THREE.Mesh[] = []

  for (const seg of segments) {
    const dir = [seg.end[0] - seg.start[0], seg.end[1] - seg.start[1]]
    const len = Math.hypot(dir[0], dir[1])
    if (len < EPS) continue
    const normal = wallNormal(seg.start, seg.end)

    const a = [seg.start[0] - normal[0] * wall.thickness / 2, seg.start[1] - normal[1] * wall.thickness / 2]
    const b = [seg.start[0] + normal[0] * wall.thickness / 2, seg.start[1] + normal[1] * wall.thickness / 2]
    const c = [seg.end[0] + normal[0] * wall.thickness / 2, seg.end[1] + normal[1] * wall.thickness / 2]
    const d = [seg.end[0] - normal[0] * wall.thickness / 2, seg.end[1] - normal[1] * wall.thickness / 2]

    const shape = new THREE.Shape()
    shape.moveTo(a[0], a[1])
    shape.lineTo(b[0], b[1])
    shape.lineTo(c[0], c[1])
    shape.lineTo(d[0], d[1])
    shape.closePath()

    const geo = new THREE.ExtrudeGeometry(shape, { depth: wallHeight, bevelEnabled: false })
    geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))
    geo.translate(0, wallHeight, 0)

    const mesh = new THREE.Mesh(geo, withSurfaceVariation(wallMaterial(wall.color, wall.material)))
    mesh.castShadow = true
    mesh.receiveShadow = true
    mesh.userData = { type: 'wall', id: wall.id }
    meshes.push(mesh)
  }

  return meshes
}

function buildRoomFloor(room: Room): THREE.Mesh | null {
  if (room.polygon.length < 3) return null
  const shape = new THREE.Shape()
  shape.moveTo(room.polygon[0][0], room.polygon[0][1])
  for (let i = 1; i < room.polygon.length; i++) {
    shape.lineTo(room.polygon[i][0], room.polygon[i][1])
  }
  shape.closePath()

  const geo = new THREE.ShapeGeometry(shape)
  geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))
  geo.translate(0, 0.001, 0)

  const mat = withSurfaceVariation(floorMaterial(room.color, room.material))
  const mesh = new THREE.Mesh(geo, mat)
  mesh.receiveShadow = true
  mesh.userData = { type: 'room', id: room.id }
  return mesh
}

function buildOpeningMesh(op: Opening, wall: Wall): THREE.Mesh | null {
  const normal = wallNormal(wall.start, wall.end)
  const angle = Math.atan2(normal[0], normal[1])
  const geo = new THREE.PlaneGeometry(op.width, op.height)
  const mesh = new THREE.Mesh(geo, openingMaterial())
  mesh.position.set(op.position[0], op.sill_height + op.height / 2, op.position[1])
  mesh.rotation.y = angle
  mesh.userData = { type: 'opening', id: op.id }
  return mesh
}

function buildStairwell(stair: Stair, floorHeight: number): THREE.Mesh | null {
  const { width, depth } = stair
  const halfW = width / 2
  const halfD = depth / 2
  const shape = new THREE.Shape()
  shape.moveTo(-halfW, -halfD)
  shape.lineTo(halfW, -halfD)
  shape.lineTo(halfW, halfD)
  shape.lineTo(-halfW, halfD)
  shape.closePath()

  const geo = new THREE.ExtrudeGeometry(shape, { depth: floorHeight, bevelEnabled: false })
  geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))
  geo.translate(0, floorHeight, 0)

  const mesh = new THREE.Mesh(geo, slabMaterial())
  mesh.castShadow = true
  mesh.receiveShadow = true
  mesh.position.set(stair.position[0], 0, stair.position[1])
  mesh.userData = { type: 'stair', id: stair.id }
  return mesh
}

export function BuildingModel({ geometry, selectedElement, showWalls = true, showFloors = true, showRoof = false }: { geometry: FloorPlanGeometry; selectedElement?: Selection; showWalls?: boolean; showFloors?: boolean; showRoof?: boolean }) {
  const group = useMemo(() => {
    const g = new THREE.Group()

    // Render every floor, offset vertically by its elevation so multi-floor
    // buildings stack properly. Stairwells connect adjacent floor levels.
    const floors = [...geometry.floors].sort((a, b) => a.level - b.level)
    for (const floor of floors) {
      const floorOffset = floor.elevation
      const wallHeight = floor.wall_height
      const slabThickness = floor.slab_thickness

      // --- Footprint slabs ---
      for (const ring of floor.footprint) {
        if (ring.length < 3) continue
        const shape = new THREE.Shape()
        shape.moveTo(ring[0][0], ring[0][1])
        for (let i = 1; i < ring.length; i++) shape.lineTo(ring[i][0], ring[i][1])
        shape.closePath()

        const geo = new THREE.ExtrudeGeometry(shape, { depth: slabThickness, bevelEnabled: false })
        geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))

        const mesh = new THREE.Mesh(geo, slabMaterial())
        mesh.receiveShadow = true
        mesh.position.y = floorOffset
        g.add(mesh)
      }

      // --- Room floors ---
      if (showFloors) {
        for (const room of floor.rooms) {
          const mesh = buildRoomFloor(room)
          if (!mesh) continue
          if (selectedElement?.type === 'room' && room.id === selectedElement.id) {
            mesh.material = new THREE.MeshStandardMaterial({ color: HIGHLIGHT_COLOR, emissive: HIGHLIGHT_COLOR, emissiveIntensity: 0.5 })
          }
          mesh.position.y = floorOffset
          g.add(mesh)
        }
      }

      // --- Walls (segmented for openings) ---
      if (showWalls) {
        for (const wall of floor.walls) {
          for (const mesh of buildWallMesh(wall, wallHeight, floor.openings)) {
            if (selectedElement?.type === 'wall' && wall.id === selectedElement.id) {
              mesh.material = new THREE.MeshStandardMaterial({ color: HIGHLIGHT_COLOR, emissive: HIGHLIGHT_COLOR, emissiveIntensity: 0.5 })
            }
            mesh.position.y = floorOffset
            g.add(mesh)
          }
        }
      }

      // --- Openings (visual frames) ---
      for (const op of floor.openings) {
        if (!op.wall_id) continue
        const wall = floor.walls.find((w) => w.id === op.wall_id)
        if (!wall) continue
        const mesh = buildOpeningMesh(op, wall)
        if (!mesh) continue
        if (selectedElement?.type === 'opening' && op.id === selectedElement.id) {
          mesh.material = new THREE.MeshStandardMaterial({ color: HIGHLIGHT_COLOR, emissive: HIGHLIGHT_COLOR, emissiveIntensity: 0.8 })
        }
        mesh.position.y = floorOffset
        g.add(mesh)
      }

      // --- Stairwells connecting this floor to other levels ---
      for (const stair of floor.stairs) {
        const mesh = buildStairwell(stair, wallHeight + slabThickness)
        if (!mesh) continue
        mesh.position.y = floorOffset
        g.add(mesh)
      }

      // --- Ceiling / roof slabs ---
      if (showRoof) {
        for (const ring of floor.footprint) {
          if (ring.length < 3) continue
          const shape = new THREE.Shape()
          shape.moveTo(ring[0][0], ring[0][1])
          for (let i = 1; i < ring.length; i++) shape.lineTo(ring[i][0], ring[i][1])
          shape.closePath()
          const geo = new THREE.ExtrudeGeometry(shape, { depth: slabThickness, bevelEnabled: false })
          geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))
          geo.translate(0, wallHeight + slabThickness, 0)
          const mesh = new THREE.Mesh(geo, slabMaterial())
          mesh.castShadow = true
          mesh.receiveShadow = true
          mesh.position.y = floorOffset
          g.add(mesh)
        }
      }
    }

    return g
  }, [geometry, selectedElement, showWalls, showFloors, showRoof])

  return <primitive object={group} />
}
