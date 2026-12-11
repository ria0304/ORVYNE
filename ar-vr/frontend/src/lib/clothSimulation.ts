/**
 * Position-based cloth relaxation (Verlet integration + distance constraints).
 *
 * This is a real mass-spring style simulation used to drape procedural garment
 * meshes over the avatar body: gravity pulls the free vertices down, structural
 * edges keep the fabric from stretching, pinned vertices anchor it at the
 * shoulders, and a collision callback keeps it outside the body. It is a
 * single-layer, low-resolution relaxation pass - not a production cloth engine
 * with bending, self-collision or fabric anisotropy.
 *
 * The simulation is deterministic: fixed order, fixed timestep, no randomness.
 */

export interface ClothPoint {
  x: number
  y: number
  z: number
}

export interface ClothOptions {
  /** Downward acceleration in metres per second squared. */
  gravity?: number
  /** Fraction of velocity kept each step (0 = heavy damping, 1 = none). */
  damping?: number
  /** Constraint iterations per step. */
  iterations?: number
  /** Simulation steps. */
  steps?: number
  /** Fixed timestep in seconds. */
  dt?: number
  /** Anchor a vertex: it never moves. */
  isPinned?: (index: number, position: ClothPoint) => boolean
  /** Project a vertex back outside the body after each iteration. */
  collide?: (position: ClothPoint) => ClothPoint
}

const DEFAULT_GRAVITY = 9.81
const DEFAULT_DAMPING = 0.06
const DEFAULT_ITERATIONS = 3
const DEFAULT_STEPS = 20
const DEFAULT_DT = 1 / 60

/** Unique undirected edges from a triangle index list. */
export function edgeList(indices: ArrayLike<number>): Uint32Array {
  const seen = new Set<number>()
  const edges: number[] = []
  const add = (a: number, b: number) => {
    const lo = Math.min(a, b)
    const hi = Math.max(a, b)
    const key = lo * 0x100000 + hi
    if (seen.has(key)) return
    seen.add(key)
    edges.push(lo, hi)
  }
  for (let i = 0; i + 2 < indices.length; i += 3) {
    add(indices[i], indices[i + 1])
    add(indices[i + 1], indices[i + 2])
    add(indices[i + 2], indices[i])
  }
  return Uint32Array.from(edges)
}

/**
 * Relax a flat xyz vertex array towards a draped rest shape.
 * Returns a new Float32Array with the same layout; the input is not modified.
 */
export function relaxCloth(
  vertices: ArrayLike<number>,
  indices: ArrayLike<number>,
  options: ClothOptions = {},
): Float32Array {
  const count = Math.floor(vertices.length / 3)
  const position = new Float32Array(count * 3)
  const previous = new Float32Array(count * 3)
  for (let i = 0; i < count * 3; i++) {
    position[i] = Number(vertices[i]) || 0
    previous[i] = position[i]
  }
  const pinned = new Uint8Array(count)
  for (let i = 0; i < count; i++) {
    const isPinned = options.isPinned?.(i, { x: position[i * 3], y: position[i * 3 + 1], z: position[i * 3 + 2] })
    pinned[i] = isPinned ? 1 : 0
  }

  const edges = edgeList(indices)
  const rest = new Float32Array(edges.length / 2)
  for (let e = 0; e < rest.length; e++) {
    const a = edges[e * 2]
    const b = edges[e * 2 + 1]
    rest[e] = Math.hypot(
      position[a * 3] - position[b * 3],
      position[a * 3 + 1] - position[b * 3 + 1],
      position[a * 3 + 2] - position[b * 3 + 2],
    )
  }

  const gravity = options.gravity ?? DEFAULT_GRAVITY
  const damping = Math.max(0, Math.min(1, options.damping ?? DEFAULT_DAMPING))
  const iterations = Math.max(1, Math.floor(options.iterations ?? DEFAULT_ITERATIONS))
  const steps = Math.max(0, Math.floor(options.steps ?? DEFAULT_STEPS))
  const dt = options.dt ?? DEFAULT_DT
  const dt2 = dt * dt

  for (let step = 0; step < steps; step++) {
    // Verlet integration.
    for (let i = 0; i < count; i++) {
      if (pinned[i]) {
        previous[i * 3] = position[i * 3]
        previous[i * 3 + 1] = position[i * 3 + 1]
        previous[i * 3 + 2] = position[i * 3 + 2]
        continue
      }
      for (let axis = 0; axis < 3; axis++) {
        const at = i * 3 + axis
        const velocity = (position[at] - previous[at]) * (1 - damping)
        previous[at] = position[at]
        position[at] += velocity + (axis === 1 ? -gravity * dt2 : 0)
      }
    }

    // Constraint projection.
    for (let iteration = 0; iteration < iterations; iteration++) {
      for (let e = 0; e < rest.length; e++) {
        const a = edges[e * 2]
        const b = edges[e * 2 + 1]
        const wa = pinned[a] ? 0 : 1
        const wb = pinned[b] ? 0 : 1
        const weight = wa + wb
        if (!weight) continue
        const dx = position[b * 3] - position[a * 3]
        const dy = position[b * 3 + 1] - position[a * 3 + 1]
        const dz = position[b * 3 + 2] - position[a * 3 + 2]
        const length = Math.hypot(dx, dy, dz)
        if (length < 1e-6) continue
        const difference = (length - rest[e]) / length
        if (wa) {
          position[a * 3] += dx * difference * (wa / weight)
          position[a * 3 + 1] += dy * difference * (wa / weight)
          position[a * 3 + 2] += dz * difference * (wa / weight)
        }
        if (wb) {
          position[b * 3] -= dx * difference * (wb / weight)
          position[b * 3 + 1] -= dy * difference * (wb / weight)
          position[b * 3 + 2] -= dz * difference * (wb / weight)
        }
      }
      if (options.collide) {
        for (let i = 0; i < count; i++) {
          if (pinned[i]) continue
          const corrected = options.collide({ x: position[i * 3], y: position[i * 3 + 1], z: position[i * 3 + 2] })
          position[i * 3] = corrected.x
          position[i * 3 + 1] = corrected.y
          position[i * 3 + 2] = corrected.z
        }
      }
    }
  }
  return position
}

/**
 * Elliptical-cylinder collision: keeps a point outside the torso cross-section
 * at its height (the avatar torso is approximated as an ellipse in x/z).
 */
export function ellipseCollision(radiusX: number, radiusZ: number, margin = 0.01) {
  const rx = radiusX + margin
  const rz = radiusZ + margin
  return (point: ClothPoint): ClothPoint => {
    const nx = point.x / rx
    const nz = point.z / rz
    const distance = Math.hypot(nx, nz)
    if (distance >= 1) return point
    if (distance < 1e-6) {
      // Exactly on the axis: no direction is defined, push out along +x.
      return { x: rx, y: point.y, z: 0 }
    }
    const scale = 1 / distance
    return { x: point.x * scale, y: point.y, z: point.z * scale }
  }
}
