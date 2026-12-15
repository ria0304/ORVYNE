/**
 * Position-based cloth relaxation (Verlet integration + distance constraints).
 *
 * This is a real mass-spring style simulation used to drape procedural garment
 * meshes over the avatar body: gravity pulls the free vertices down, structural
 * edges keep the fabric from stretching, pinned vertices anchor it at the
 * shoulders, a collision callback keeps it outside the body, and an optional
 * spatial-hash pass keeps non-adjacent fabric points from passing through one
 * another. It is a single-layer, low-resolution relaxation pass - not a
 * production cloth engine with fabric anisotropy.
 *
 * The simulation is deterministic: fixed order, fixed timestep, no randomness.
 */

export interface ClothPoint {
  x: number
  y: number
  z: number
}

export type ClothQuality = 'low' | 'balanced' | 'high'

export interface ClothQualityPreset {
  steps: number
  iterations: number
  bendingIterations: number
}

/** Quality presets trade simulation work for stability; 'balanced' is the default. */
export const CLOTH_QUALITY_PRESETS: Record<ClothQuality, ClothQualityPreset> = {
  low: { steps: 12, iterations: 2, bendingIterations: 1 },
  balanced: { steps: 20, iterations: 3, bendingIterations: 2 },
  high: { steps: 32, iterations: 5, bendingIterations: 3 },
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
  /** Bending constraint iterations per step. */
  bendingIterations?: number
  /** Bending stiffness in 0..1 (0 disables bending constraints). */
  bendingStiffness?: number
  /** Constant acceleration applied to free vertices, e.g. wind (m/s²). */
  wind?: ClothPoint
  /** Extra acceleration from the avatar's change in velocity (m/s²). */
  inertia?: ClothPoint
  /** Quality preset supplying steps/iterations when they are not set explicitly. */
  quality?: ClothQuality
  /** Anchor a vertex: it never moves. */
  isPinned?: (index: number, position: ClothPoint) => boolean
  /** Project a vertex back outside the body after each iteration. */
  collide?: (position: ClothPoint) => ClothPoint
  /** Push non-adjacent vertices apart so the fabric cannot pass through itself. */
  selfCollision?: boolean
  /** Minimum separation for self-collision (defaults to half the mean rest edge). */
  selfCollisionDistance?: number
  /** Self-collision correction strength in 0..1 (defaults to 1). */
  selfCollisionStiffness?: number
  /**
   * Fabric anisotropy in 0..1. 0 is an isotropic weave; 1 makes the weft
   * (horizontal) threads fully stiff while the warp (vertical) threads are
   * fully slack, so the cloth stretches along one axis more than the other.
   */
  anisotropy?: number
  /**
   * Optional reference pose used to measure rest edge lengths and weave
   * orientation. Defaults to `vertices`. Pass the true rest shape here when
   * warm-starting from a previously draped pose so the solver relaxes toward
   * the garment's rest lengths instead of treating the sagged pose as rest.
   */
  restVertices?: ArrayLike<number>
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
 * Bending constraints for a triangle mesh: for every interior edge, connect
 * the two opposite vertices of the adjacent triangles. Keeping those pairs near
 * their rest distance resists sharp folds, which is what gives cloth stiffness.
 */
export function bendingList(indices: ArrayLike<number>): Uint32Array {
  const opposite = new Map<number, number>()
  const pairs: number[] = []
  const seen = new Set<number>()
  for (let i = 0; i + 2 < indices.length; i += 3) {
    const triangle = [indices[i], indices[i + 1], indices[i + 2]]
    for (let corner = 0; corner < 3; corner += 1) {
      const a = triangle[corner]
      const b = triangle[(corner + 1) % 3]
      const c = triangle[(corner + 2) % 3]
      const lo = Math.min(a, b)
      const hi = Math.max(a, b)
      const key = lo * 0x100000 + hi
      const other = opposite.get(key)
      if (other === undefined) {
        opposite.set(key, c)
        continue
      }
      const pairLo = Math.min(other, c)
      const pairHi = Math.max(other, c)
      const pairKey = pairLo * 0x100000 + pairHi
      if (pairLo === pairHi || seen.has(pairKey)) continue
      seen.add(pairKey)
      pairs.push(pairLo, pairHi)
    }
  }
  return Uint32Array.from(pairs)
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
  // Rest lengths and weave orientation come from the reference pose, which may
  // differ from the starting pose when the caller warm-starts from a previous
  // drape (live motion). Defaults to the input vertices for backwards
  // compatibility.
  const restSource = options.restVertices && options.restVertices.length >= count * 3
    ? options.restVertices
    : vertices
  const restLengths = (list: Uint32Array): Float32Array => {
    const lengths = new Float32Array(list.length / 2)
    for (let e = 0; e < lengths.length; e++) {
      const a = list[e * 2]
      const b = list[e * 2 + 1]
      lengths[e] = Math.hypot(
        restSource[a * 3] - restSource[b * 3],
        restSource[a * 3 + 1] - restSource[b * 3 + 1],
        restSource[a * 3 + 2] - restSource[b * 3 + 2],
      )
    }
    return lengths
  }
  const rest = restLengths(edges)
  // Per-edge stiffness for an anisotropic weave: an edge aligned with the weft
  // keeps full stiffness, an edge along the warp keeps (1 - anisotropy).
  const anisotropy = Math.max(0, Math.min(1, options.anisotropy ?? 0))
  const edgeWeights = new Float32Array(rest.length).fill(1)
  if (anisotropy > 0) {
    for (let e = 0; e < edgeWeights.length; e++) {
      const a = edges[e * 2]
      const b = edges[e * 2 + 1]
      const dx = Math.abs(restSource[b * 3] - restSource[a * 3])
      const dy = Math.abs(restSource[b * 3 + 1] - restSource[a * 3 + 1])
      const dz = Math.abs(restSource[b * 3 + 2] - restSource[a * 3 + 2])
      const total = dx + dy + dz
      const weft = total > 1e-9 ? dx / total : 0.5
      edgeWeights[e] = 1 - anisotropy * (1 - weft)
    }
  }
  const bending = bendingList(indices)
  const bendingRest = restLengths(bending)

  const neighbourPairs = new Set<number>()
  const addNeighbour = (a: number, b: number) => {
    const lo = Math.min(a, b)
    const hi = Math.max(a, b)
    neighbourPairs.add(lo * count + hi)
  }
  for (let e = 0; e < edges.length; e += 2) addNeighbour(edges[e], edges[e + 1])
  for (let e = 0; e < bending.length; e += 2) addNeighbour(bending[e], bending[e + 1])
  let meanEdge = 0
  if (rest.length) {
    for (let e = 0; e < rest.length; e++) meanEdge += rest[e]
    meanEdge /= rest.length
  }
  const selfDistance = Math.max(1e-4, options.selfCollisionDistance ?? Math.max(meanEdge * 0.5, 0.005))
  const selfStiffness = Math.max(0, Math.min(1, options.selfCollisionStiffness ?? 1))
  const selfCollision = Boolean(options.selfCollision) && selfStiffness > 0 && count > 1
  const selfCell = Math.max(selfDistance, 1e-4)
  const isNeighbour = (a: number, b: number) => neighbourPairs.has(Math.min(a, b) * count + Math.max(a, b))

  const pushApart = () => {
    if (!selfCollision) return
    const buckets = new Map<string, number[]>()
    for (let i = 0; i < count; i++) {
      const key = `${Math.floor(position[i * 3] / selfCell)},${Math.floor(position[i * 3 + 1] / selfCell)},${Math.floor(position[i * 3 + 2] / selfCell)}`
      const bucket = buckets.get(key)
      if (bucket) bucket.push(i)
      else buckets.set(key, [i])
    }
    const minDistanceSq = selfDistance * selfDistance
    for (let i = 0; i < count; i++) {
      const cx = Math.floor(position[i * 3] / selfCell)
      const cy = Math.floor(position[i * 3 + 1] / selfCell)
      const cz = Math.floor(position[i * 3 + 2] / selfCell)
      for (let ox = -1; ox <= 1; ox++) {
        for (let oy = -1; oy <= 1; oy++) {
          for (let oz = -1; oz <= 1; oz++) {
            const bucket = buckets.get(`${cx + ox},${cy + oy},${cz + oz}`)
            if (!bucket) continue
            for (const j of bucket) {
              if (j <= i || isNeighbour(i, j)) continue
              if (pinned[i] && pinned[j]) continue
              const dx = position[j * 3] - position[i * 3]
              const dy = position[j * 3 + 1] - position[i * 3 + 1]
              const dz = position[j * 3 + 2] - position[i * 3 + 2]
              const distanceSq = dx * dx + dy * dy + dz * dz
              if (distanceSq >= minDistanceSq || distanceSq < 1e-12) continue
              const distance = Math.sqrt(distanceSq)
              const wi = pinned[i] ? 0 : 1
              const wj = pinned[j] ? 0 : 1
              const weight = wi + wj
              const correction = ((selfDistance - distance) / distance) * selfStiffness
              if (wi) {
                position[i * 3] -= dx * correction * (wi / weight)
                position[i * 3 + 1] -= dy * correction * (wi / weight)
                position[i * 3 + 2] -= dz * correction * (wi / weight)
              }
              if (wj) {
                position[j * 3] += dx * correction * (wj / weight)
                position[j * 3 + 1] += dy * correction * (wj / weight)
                position[j * 3 + 2] += dz * correction * (wj / weight)
              }
            }
          }
        }
      }
    }
  }

  const preset = CLOTH_QUALITY_PRESETS[options.quality ?? 'balanced']
  const gravity = options.gravity ?? DEFAULT_GRAVITY
  const damping = Math.max(0, Math.min(1, options.damping ?? DEFAULT_DAMPING))
  const iterations = Math.max(1, Math.floor(options.iterations ?? preset.iterations))
  const bendingIterations = Math.max(0, Math.floor(options.bendingIterations ?? preset.bendingIterations))
  const steps = Math.max(0, Math.floor(options.steps ?? preset.steps))
  const bendingStiffness = Math.max(0, Math.min(1, options.bendingStiffness ?? 0))
  const dt = options.dt ?? DEFAULT_DT
  const dt2 = dt * dt
  const external = {
    x: (options.wind?.x ?? 0) + (options.inertia?.x ?? 0),
    y: (options.wind?.y ?? 0) + (options.inertia?.y ?? 0),
    z: (options.wind?.z ?? 0) + (options.inertia?.z ?? 0),
  }

  const project = (list: Uint32Array, lengths: Float32Array, stiffness: number, weights?: Float32Array) => {
    if (stiffness <= 0) return
    for (let e = 0; e < lengths.length; e++) {
      const a = list[e * 2]
      const b = list[e * 2 + 1]
      const wa = pinned[a] ? 0 : 1
      const wb = pinned[b] ? 0 : 1
      const weight = wa + wb
      if (!weight) continue
      const dx = position[b * 3] - position[a * 3]
      const dy = position[b * 3 + 1] - position[a * 3 + 1]
      const dz = position[b * 3 + 2] - position[a * 3 + 2]
      const length = Math.hypot(dx, dy, dz)
      if (length < 1e-6) continue
      const difference = ((length - lengths[e]) / length) * stiffness * (weights ? weights[e] : 1)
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
  }

  for (let step = 0; step < steps; step++) {
    // Verlet integration with gravity, wind and body-motion inertia.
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
        const acceleration = (axis === 0 ? external.x : axis === 1 ? external.y - gravity : external.z)
        position[at] += velocity + acceleration * dt2
      }
    }

    // Structural constraint projection (stretch resistance).
    for (let iteration = 0; iteration < iterations; iteration++) {
      project(edges, rest, 1, edgeWeights)
      if (options.collide) {
        for (let i = 0; i < count; i++) {
          if (pinned[i]) continue
          const corrected = options.collide({ x: position[i * 3], y: position[i * 3 + 1], z: position[i * 3 + 2] })
          position[i * 3] = corrected.x
          position[i * 3 + 1] = corrected.y
          position[i * 3 + 2] = corrected.z
        }
      }
      pushApart()
    }

    // Bending constraint projection (fabric stiffness).
    for (let iteration = 0; iteration < bendingIterations; iteration++) {
      project(bending, bendingRest, bendingStiffness)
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

/**
 * Per-joint acceleration from a change in linear/angular motion. The avatar
 * animation loop computes each joint's world velocity, differentiates it and
 * passes the result to the solver as `inertia`, so fabric swings when the body
 * accelerates instead of only sagging under gravity.
 */
export function inertiaFromMotion(motion: {
  velocity: ClothPoint
  previousVelocity?: ClothPoint
  dt: number
  gain?: number
}): ClothPoint {
  const dt = motion.dt > 0 ? motion.dt : 1 / 60
  const previous = motion.previousVelocity ?? { x: 0, y: 0, z: 0 }
  const gain = motion.gain ?? 1
  return {
    x: ((motion.velocity.x - previous.x) / dt) * gain,
    y: ((motion.velocity.y - previous.y) / dt) * gain,
    z: ((motion.velocity.z - previous.z) / dt) * gain,
  }
}
