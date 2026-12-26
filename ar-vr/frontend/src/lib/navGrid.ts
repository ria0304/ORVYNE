import type { WallCollider } from './collision'

/**
 * Shared navigation grid used by Lane neighbours, venue NPCs and Luna.
 *
 * The world's colliders are line segments with a radius. This module rasterises
 * them into a bounded occupancy grid, runs A* on the free cells and then
 * smooths the result against the raw colliders so movers follow short, natural
 * legs instead of cell staircases. It is deliberately pure: no Three.js scene,
 * no WebGL, so it can be unit-tested and shared by every moving actor.
 *
 * Everything here works in plan space (x, z). Vertical gating is handled by the
 * caller's collider filtering (`yMin`/`yMax`), matching `resolveCollisions`.
 */

export interface NavPoint {
  x: number
  z: number
}

export interface NavBounds {
  minX: number
  maxX: number
  minZ: number
  maxZ: number
}

export interface NavGridOptions {
  /** Side length of a grid cell in metres. Smaller is more precise but slower. */
  cell?: number
  /** Extra clearance demanded beyond a collider's own radius. */
  clearance?: number
  /** Upper bound on the number of cells; paths outside this return null. */
  maxCells?: number
}

export const NAV_CELL = 1.5
export const NAV_CLEARANCE = 0.4
export const NAV_MAX_CELLS = 12000

const DEFAULT_CELL = NAV_CELL
const DEFAULT_CLEARANCE = NAV_CLEARANCE

function pointSegmentDistance(px: number, pz: number, ax: number, az: number, bx: number, bz: number): number {
  const dx = bx - ax
  const dz = bz - az
  const lenSq = dx * dx + dz * dz
  const t = lenSq > 0 ? Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / lenSq)) : 0
  return Math.hypot(px - (ax + dx * t), pz - (az + dz * t))
}

function segmentSegmentDistance(
  ax: number, az: number, bx: number, bz: number,
  cx: number, cz: number, dx: number, dz: number,
): number {
  const orient = (px: number, pz: number, qx: number, qz: number, rx: number, rz: number) =>
    (qx - px) * (rz - pz) - (qz - pz) * (rx - px)
  const d1 = orient(cx, cz, dx, dz, ax, az)
  const d2 = orient(cx, cz, dx, dz, bx, bz)
  const d3 = orient(ax, az, bx, bz, cx, cz)
  const d4 = orient(ax, az, bx, bz, dx, dz)
  if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return 0
  return Math.min(
    pointSegmentDistance(ax, az, cx, cz, dx, dz),
    pointSegmentDistance(bx, bz, cx, cz, dx, dz),
    pointSegmentDistance(cx, cz, ax, az, bx, bz),
    pointSegmentDistance(dx, dz, ax, az, bx, bz),
  )
}

/** The first collider blocking a plan-space segment, or null when clear. */
export function segmentBlocker(
  a: NavPoint,
  b: NavPoint,
  colliders: readonly WallCollider[],
  clearance = 0,
): WallCollider | null {
  for (const collider of colliders) {
    if (segmentSegmentDistance(a.x, a.z, b.x, b.z, collider.ax, collider.az, collider.bx, collider.bz) <= collider.r + clearance) {
      return collider
    }
  }
  return null
}

/** True when a straight plan-space leg keeps `clearance` metres from every wall. */
export function isPlanSegmentClear(
  a: NavPoint,
  b: NavPoint,
  colliders: readonly WallCollider[],
  clearance = 0,
): boolean {
  return segmentBlocker(a, b, colliders, clearance) === null
}

function boundsFor(a: NavPoint, b: NavPoint, pad: number): NavBounds {
  return {
    minX: Math.min(a.x, b.x) - pad,
    maxX: Math.max(a.x, b.x) + pad,
    minZ: Math.min(a.z, b.z) - pad,
    maxZ: Math.max(a.z, b.z) + pad,
  }
}

export class NavigationGrid {
  readonly bounds: NavBounds
  readonly cell: number
  readonly clearance: number
  readonly cols: number
  readonly rows: number
  readonly colliders: readonly WallCollider[]
  private readonly blocked: Uint8Array

  constructor(
    colliders: readonly WallCollider[],
    bounds: NavBounds,
    options: NavGridOptions = {},
  ) {
    this.cell = Math.max(0.25, options.cell ?? DEFAULT_CELL)
    this.clearance = Math.max(0, options.clearance ?? DEFAULT_CLEARANCE)
    this.colliders = colliders
    this.bounds = bounds
    this.cols = Math.max(1, Math.ceil((bounds.maxX - bounds.minX) / this.cell))
    this.rows = Math.max(1, Math.ceil((bounds.maxZ - bounds.minZ) / this.cell))
    this.blocked = new Uint8Array(this.cols * this.rows)
    for (let j = 0; j < this.rows; j++) {
      for (let i = 0; i < this.cols; i++) {
        const centre = this.centreOf(i, j)
        for (const collider of colliders) {
          if (pointSegmentDistance(centre.x, centre.z, collider.ax, collider.az, collider.bx, collider.bz) <= collider.r + this.clearance) {
            this.blocked[j * this.cols + i] = 1
            break
          }
        }
      }
    }
  }

  private centreOf(i: number, j: number): NavPoint {
    return {
      x: this.bounds.minX + (i + 0.5) * this.cell,
      z: this.bounds.minZ + (j + 0.5) * this.cell,
    }
  }

  private cellOf(point: NavPoint): { i: number; j: number } {
    return {
      i: Math.max(0, Math.min(this.cols - 1, Math.floor((point.x - this.bounds.minX) / this.cell))),
      j: Math.max(0, Math.min(this.rows - 1, Math.floor((point.z - this.bounds.minZ) / this.cell))),
    }
  }

  isBlockedCell(i: number, j: number): boolean {
    if (i < 0 || j < 0 || i >= this.cols || j >= this.rows) return true
    return this.blocked[j * this.cols + i] === 1
  }

  isBlocked(point: NavPoint): boolean {
    const { i, j } = this.cellOf(point)
    return this.isBlockedCell(i, j)
  }

  /**
   * Nearest unblocked cell centre to `point`, searching outward in rings. Used
   * when a mover's feet (or a goal) land inside a rasterised wall.
   */
  nearestOpen(point: NavPoint): NavPoint | null {
    const { i, j } = this.cellOf(point)
    if (!this.isBlockedCell(i, j)) return this.centreOf(i, j)
    const maxRing = Math.max(this.cols, this.rows)
    for (let ring = 1; ring <= maxRing; ring++) {
      let best: NavPoint | null = null
      let bestDistance = Infinity
      for (let dj = -ring; dj <= ring; dj++) {
        for (let di = -ring; di <= ring; di++) {
          if (Math.max(Math.abs(di), Math.abs(dj)) !== ring) continue
          const ni = i + di
          const nj = j + dj
          if (this.isBlockedCell(ni, nj)) continue
          const centre = this.centreOf(ni, nj)
          const distance = Math.hypot(centre.x - point.x, centre.z - point.z)
          if (distance < bestDistance) {
            bestDistance = distance
            best = centre
          }
        }
      }
      if (best) return best
    }
    return null
  }

  /**
   * A* between two plan points. Returns smoothed waypoints that exclude the
   * start and include `to`, or null when the goal is unreachable/outside.
   */
  findPath(from: NavPoint, to: NavPoint): NavPoint[] | null {
    const start = this.nearestOpen(from)
    const goal = this.nearestOpen(to)
    if (!start || !goal) return null
    const startCell = this.cellOf(start)
    const goalCell = this.cellOf(goal)
    const startIdx = startCell.j * this.cols + startCell.i
    const goalIdx = goalCell.j * this.cols + goalCell.i
    if (startIdx === goalIdx) return [{ x: to.x, z: to.z }]

    const came = new Map<number, number>()
    const gScore = new Map<number, number>([[startIdx, 0]])
    const open = new Map<number, number>([[startIdx, 0]])
    const heuristic = (idx: number) =>
      Math.abs((idx % this.cols) - goalCell.i) + Math.abs(Math.floor(idx / this.cols) - goalCell.j)
    let found = false
    while (open.size > 0) {
      let current = -1
      let bestF = Infinity
      for (const [idx, f] of open) if (f < bestF) { bestF = f; current = idx }
      open.delete(current)
      if (current === goalIdx) { found = true; break }
      const ci = current % this.cols
      const cj = Math.floor(current / this.cols)
      for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]] as const) {
        const ni = ci + di
        const nj = cj + dj
        if (this.isBlockedCell(ni, nj)) continue
        // Centre-to-centre legs must themselves be clear: at coarse cells a
        // wall can pass between two free centres on opposite sides.
        if (!isPlanSegmentClear(this.centreOf(ci, cj), this.centreOf(ni, nj), this.colliders, this.clearance)) continue
        const nIdx = nj * this.cols + ni
        const tentative = (gScore.get(current) ?? Infinity) + 1
        if (tentative < (gScore.get(nIdx) ?? Infinity)) {
          came.set(nIdx, current)
          gScore.set(nIdx, tentative)
          open.set(nIdx, tentative + heuristic(nIdx))
        }
      }
    }
    if (!found) return null

    const cells: number[] = []
    let cursor: number | undefined = goalIdx
    while (cursor !== undefined) {
      cells.push(cursor)
      if (cursor === startIdx) break
      cursor = came.get(cursor)
    }
    cells.reverse()
    const points = cells.map(idx => this.centreOf(idx % this.cols, Math.floor(idx / this.cols)))
    points.push({ x: to.x, z: to.z })
    return smoothPath(from, points, this.colliders, this.clearance)
  }
}

/**
 * String-pull a cell path: keep a waypoint only when the following point is no
 * longer directly visible, which removes staircase redundancy while preserving
 * the final goal.
 */
function smoothPath(
  from: NavPoint,
  points: NavPoint[],
  colliders: readonly WallCollider[],
  clearance: number,
): NavPoint[] {
  if (points.length <= 1) return points
  // String-pull: only emit a point when the leg after it stops being
  // directly visible from the anchor. Every emitted leg was verified clear
  // (adjacent cell legs are pre-checked during A* expansion).
  const smoothed: NavPoint[] = []
  let anchor = from
  for (let k = 0; k < points.length; k++) {
    const candidate = points[k]
    if (!isPlanSegmentClear(anchor, candidate, colliders, clearance)) {
      const prev = points[k - 1]
      if (prev && smoothed[smoothed.length - 1] !== prev) {
        smoothed.push(prev)
        anchor = prev
      } else if (!prev) {
        smoothed.push(candidate)
        anchor = candidate
      }
    }
  }
  const last = points[points.length - 1]
  if (smoothed[smoothed.length - 1] !== last) smoothed.push(last)
  return smoothed
}

/**
 * Convenience: build a local grid around the two points and solve once. This
 * is the shared primitive behind Lane-NPC detours and Luna's longer routes.
 */
export function planGridPath(
  from: NavPoint,
  to: NavPoint,
  colliders: readonly WallCollider[],
  options: NavGridOptions & { pad?: number } = {},
): NavPoint[] | null {
  if (!colliders.length) return [{ x: to.x, z: to.z }]
  const pad = Math.max(0, options.pad ?? 6)
  const bounds = boundsFor(from, to, pad)
  const cell = options.cell ?? 2
  const cols = Math.ceil((bounds.maxX - bounds.minX) / cell)
  const rows = Math.ceil((bounds.maxZ - bounds.minZ) / cell)
  const maxCells = options.maxCells ?? NAV_MAX_CELLS
  if (cols * rows > maxCells || cols < 1 || rows < 1) return null
  const grid = new NavigationGrid(colliders, bounds, {
    cell,
    clearance: options.clearance ?? NAV_CLEARANCE,
  })
  // Preserve the historical behaviour: a goal inside a wall is unreachable.
  if (grid.isBlocked(to)) return null
  return grid.findPath(from, to)
}

/** Is a point inside any collider, expanded by `clearance`? */
export function navPointBlocked(point: NavPoint, colliders: readonly WallCollider[], clearance = 0): boolean {
  for (const collider of colliders) {
    if (pointSegmentDistance(point.x, point.z, collider.ax, collider.az, collider.bx, collider.bz) <= collider.r + clearance) {
      return true
    }
  }
  return false
}
