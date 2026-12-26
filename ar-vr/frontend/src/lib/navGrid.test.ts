import { describe, expect, it } from 'vitest'
import type { WallCollider } from './collision'
import { NavigationGrid, isPlanSegmentClear, planGridPath, segmentBlocker } from './navGrid'

const wall = (ax: number, az: number, bx: number, bz: number, r = 0.12): WallCollider => ({ ax, az, bx, bz, r })

function pathIsClear(from: { x: number; z: number }, path: { x: number; z: number }[], colliders: WallCollider[], clearance: number) {
  let anchor = from
  for (const point of path) {
    expect(isPlanSegmentClear(anchor, point, colliders, clearance)).toBe(true)
    anchor = point
  }
}

describe('navGrid', () => {
  it('walks straight through open space', () => {
    const path = planGridPath({ x: 0, z: 0 }, { x: 8, z: 0 }, [], {})
    expect(path).toEqual([{ x: 8, z: 0 }])
  })

  it('detours around a wall and keeps every leg clear of it', () => {
    const colliders = [wall(0, -3, 0, 3)]
    const from = { x: -5, z: 0 }
    const to = { x: 5, z: 0 }
    const path = planGridPath(from, to, colliders, { cell: 1, pad: 6, clearance: 0.4 })
    expect(path).toBeTruthy()
    expect(Math.max(...(path ?? []).map(p => Math.abs(p.z)))).toBeGreaterThan(3.2)
    pathIsClear(from, path ?? [], colliders, 0.4)
    expect(path?.[path.length - 1]).toEqual(to)
  })

  it('treats a goal inside a wall as unreachable', () => {
    expect(planGridPath({ x: -3, z: 0 }, { x: 0, z: 0 }, [wall(0, -3, 0, 3)], {})).toBeNull()
  })

  it('snaps a blocked start out to the nearest free cell', () => {
    const colliders = [wall(0, -3, 0, 3)]
    const grid = new NavigationGrid(colliders, { minX: -6, maxX: 6, minZ: -6, maxZ: 6 }, { cell: 1 })
    expect(grid.isBlocked({ x: 0, z: 0 })).toBe(true)
    const open = grid.nearestOpen({ x: 0, z: 0 })
    expect(open).not.toBeNull()
    expect(grid.isBlocked(open!)).toBe(false)
  })

  it('reports the blocking collider for a crossing segment', () => {
    const colliders = [wall(0, -3, 0, 3)]
    expect(segmentBlocker({ x: -5, z: 0 }, { x: 5, z: 0 }, colliders)).toBe(colliders[0])
    expect(segmentBlocker({ x: -5, z: 5 }, { x: 5, z: 5 }, colliders)).toBeNull()
  })

  it('reuses one grid for several paths', () => {
    const colliders = [wall(0, -3, 0, 3)]
    const grid = new NavigationGrid(colliders, { minX: -8, maxX: 8, minZ: -8, maxZ: 8 }, { cell: 1 })
    const a = grid.findPath({ x: -5, z: 0 }, { x: 5, z: 0 })
    const b = grid.findPath({ x: -5, z: 5 }, { x: 5, z: 5 })
    expect(a).toBeTruthy()
    expect(b).toBeTruthy()
  })
})
