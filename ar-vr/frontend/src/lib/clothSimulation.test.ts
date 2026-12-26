import { describe, expect, it } from 'vitest'
import { bendingList, capsuleCollision, CLOTH_QUALITY_PRESETS, clothBudgetFor, compositeCollision, edgeList, ellipseCollision, inertiaFromMotion, relaxCloth, separateClothLayers, shouldRunClothFrame } from './clothSimulation'

function grid(size: number, spacing = 0.1) {
  const vertices: number[] = []
  for (let row = 0; row < size; row++) {
    for (let col = 0; col < size; col++) {
      vertices.push(col * spacing, row * spacing, 0)
    }
  }
  const indices: number[] = []
  for (let row = 0; row < size - 1; row++) {
    for (let col = 0; col < size - 1; col++) {
      const a = row * size + col
      const b = a + 1
      const c = a + size
      const d = c + 1
      indices.push(a, b, c, b, d, c)
    }
  }
  return { vertices, indices }
}

describe('cloth simulation', () => {
  it('builds unique triangle edges', () => {
    const edges = edgeList([0, 1, 2, 1, 3, 2])
    // (0,1) (1,2) (0,2) (1,3) (2,3)
    expect(edges.length / 2).toBe(5)
  })

  it('falls under gravity while pinned vertices stay fixed', () => {
    // A horizontal sheet pinned along one edge has slack to fold down.
    const { vertices, indices } = grid(3)
    const flat: number[] = []
    for (let i = 0; i < vertices.length; i += 3) flat.push(vertices[i], 0, vertices[i + 1])
    const result = relaxCloth(flat, indices, {
      isPinned: (_i, p) => p.z === 0,
      steps: 60,
    })
    // far row (z = 0.2) fell
    for (let i = 6; i < 9; i++) expect(result[i * 3 + 1]).toBeLessThan(-0.02)
    // pinned row unchanged
    for (let i = 0; i < 3; i++) expect(result[i * 3 + 1]).toBeCloseTo(0, 6)
  })

  it('keeps structural edge lengths near their rest length', () => {
    const { vertices, indices } = grid(3)
    const rest = edgeList(indices)
    const result = relaxCloth(vertices, indices, { isPinned: (_i, p) => p.y === 0, steps: 40, iterations: 8 })
    for (let e = 0; e < rest.length / 2; e += 2) {
      const a = rest[e * 2]
      const b = rest[e * 2 + 1]
      const length = Math.hypot(result[a * 3] - result[b * 3], result[a * 3 + 1] - result[b * 3 + 1], result[a * 3 + 2] - result[b * 3 + 2])
      expect(length).toBeGreaterThan(0.05)
      expect(length).toBeLessThan(0.2)
    }
  })

  it('keeps vertices outside the body ellipse', () => {
    const { vertices, indices } = grid(3)
    const collision = ellipseCollision(0.05, 0.05)
    const result = relaxCloth(vertices, indices, { isPinned: (_i, p) => p.y === 0, collide: collision, steps: 20 })
    // Pinned anchors are allowed to be anywhere; every free vertex stays outside.
    for (let i = 3; i < result.length / 3; i++) {
      const radius = Math.hypot(result[i * 3] / 0.06, result[i * 3 + 2] / 0.06)
      expect(radius).toBeGreaterThanOrEqual(1 - 1e-6)
    }
  })

  it('is deterministic', () => {
    const { vertices, indices } = grid(4)
    const a = relaxCloth(vertices, indices, { steps: 15 })
    const b = relaxCloth(vertices, indices, { steps: 15 })
    expect(Array.from(a)).toEqual(Array.from(b))
  })

  it('does not mutate the input vertices', () => {
    const { vertices, indices } = grid(3)
    const copy = [...vertices]
    relaxCloth(vertices, indices, { steps: 10 })
    expect(vertices).toEqual(copy)
  })

  it('derives bending constraints from shared triangle edges', () => {
    const { indices } = grid(3)
    const pairs = bendingList(indices)
    expect(pairs.length).toBeGreaterThan(0)
    expect(pairs.length % 2).toBe(0)
    for (let i = 0; i < pairs.length; i += 2) expect(pairs[i]).not.toBe(pairs[i + 1])
  })

  it('bending stiffness resists folding under gravity', () => {
    const { vertices, indices } = grid(4)
    const flat: number[] = []
    for (let i = 0; i < vertices.length; i += 3) flat.push(vertices[i], 0, vertices[i + 1])
    const pinned = (_i: number, p: { z: number }) => p.z === 0
    const soft = relaxCloth(flat, indices, { isPinned: pinned, steps: 50, bendingStiffness: 0 })
    const stiff = relaxCloth(flat, indices, { isPinned: pinned, steps: 50, bendingStiffness: 0.9 })
    const averageY = (result: Float32Array) => {
      let sum = 0
      for (let i = 0; i < result.length / 3; i++) sum += result[i * 3 + 1]
      return sum / (result.length / 3)
    }
    expect(averageY(stiff)).toBeGreaterThan(averageY(soft))
  })

  it('wind pushes free vertices along the wind direction', () => {
    const { vertices, indices } = grid(3)
    const flat: number[] = []
    for (let i = 0; i < vertices.length; i += 3) flat.push(vertices[i], 0, vertices[i + 1])
    const pinned = (_i: number, p: { z: number }) => p.z === 0
    const calm = relaxCloth(flat, indices, { isPinned: pinned, steps: 30 })
    const windy = relaxCloth(flat, indices, { isPinned: pinned, steps: 30, wind: { x: 0, y: 0, z: 8 } })
    const farZ = (result: Float32Array) => result[(result.length / 3 - 1) * 3 + 2]
    expect(farZ(windy)).toBeGreaterThan(farZ(calm))
  })

  it('separates non-adjacent vertices with self-collision enabled', () => {
    const result = relaxCloth([0, 0, 0, 0.01, 0, 0], [], {
      gravity: 0,
      dt: 0,
      steps: 1,
      iterations: 1,
      selfCollision: true,
      selfCollisionDistance: 0.1,
    })
    const distance = Math.hypot(result[3] - result[0], result[4] - result[1], result[5] - result[2])
    expect(distance).toBeCloseTo(0.1, 5)
  })

  it('does not separate vertices already joined by a structural edge', () => {
    const result = relaxCloth([0, 0, 0, 0.02, 0, 0, 0, 0.2, 0], [0, 1, 2], {
      gravity: 0,
      dt: 0,
      steps: 1,
      iterations: 1,
      selfCollision: true,
      selfCollisionDistance: 0.1,
    })
    const distance = Math.hypot(result[3] - result[0], result[4] - result[1], result[5] - result[2])
    expect(distance).toBeCloseTo(0.02, 5)
  })

  it('keeps self-collision deterministic', () => {
    const vertices = [0, 0, 0, 0.01, 0, 0, 0.02, 0.01, 0, 0, 0.02, 0]
    const a = relaxCloth(vertices, [], { gravity: 0, steps: 4, selfCollision: true, selfCollisionDistance: 0.1 })
    const b = relaxCloth(vertices, [], { gravity: 0, steps: 4, selfCollision: true, selfCollisionDistance: 0.1 })
    expect(Array.from(a)).toEqual(Array.from(b))
  })

  it('quality presets trade iterations for stability', () => {
    expect(CLOTH_QUALITY_PRESETS.high.steps).toBeGreaterThan(CLOTH_QUALITY_PRESETS.low.steps)
    expect(CLOTH_QUALITY_PRESETS.high.iterations).toBeGreaterThan(CLOTH_QUALITY_PRESETS.low.iterations)
    const { vertices, indices } = grid(3)
    const low = relaxCloth(vertices, indices, { quality: 'low' })
    const high = relaxCloth(vertices, indices, { quality: 'high' })
    expect(Array.from(low)).not.toEqual(Array.from(high))
  })

  it('relaxes toward restVertices when warm-started from a stretched pose', () => {
    const { vertices, indices } = grid(3)
    // Stretched horizontally (x doubled) — pretending last frame's drape. The
    // true rest pose is the original grid, so rest lengths must come from it.
    const stretched = vertices.map((value, index) => (index % 3 === 0 ? value * 2 : value))
    const warm = relaxCloth(stretched, indices, { restVertices: vertices, gravity: 0, steps: 40, iterations: 8 })
    const cold = relaxCloth(stretched, indices, { gravity: 0, steps: 40, iterations: 8 })
    const horizontalSpan = (result: Float32Array) => {
      // Distance between the first two vertices of the top row (a horizontal edge).
      return Math.hypot(result[3] - result[0], result[4] - result[1], result[5] - result[2])
    }
    // Warm-started relaxes the horizontal edge back toward the true 0.1m rest
    // length; the cold solve treats the stretched 0.2m pose as its rest.
    expect(horizontalSpan(warm)).toBeLessThan(horizontalSpan(cold))
    expect(horizontalSpan(warm)).toBeCloseTo(0.1, 1)
  })

  it('stays bounded when repeatedly warm-started under motion', () => {
    const { vertices, indices } = grid(4)
    let previous: Float32Array = Float32Array.from(vertices)
    let maxFrameStep = 0
    for (let frame = 0; frame < 90; frame += 1) {
      const next = relaxCloth(previous, indices, {
        restVertices: vertices,
        isPinned: (_index, point) => point.y === 0,
        steps: 6,
        iterations: 2,
        selfCollision: true,
        selfCollisionDistance: 0.012,
        inertia: { x: 6 * Math.sin(frame * 0.3), y: 0, z: 4 * Math.cos(frame * 0.2) },
      })
      let step = 0
      for (let i = 0; i < next.length; i += 1) {
        expect(Number.isFinite(next[i])).toBe(true)
        step = Math.max(step, Math.abs(next[i] - previous[i]))
      }
      maxFrameStep = Math.max(maxFrameStep, step)
      previous = next
    }
    // No runaway: a frame's motion stays small relative to the 0.1m grid.
    expect(maxFrameStep).toBeLessThan(0.25)
  })
})

describe('inertiaFromMotion', () => {
  it('turns a change in joint velocity into acceleration', () => {
    const steady = inertiaFromMotion({ velocity: { x: 2, y: 0, z: 0 }, previousVelocity: { x: 2, y: 0, z: 0 }, dt: 0.5 })
    expect(steady).toEqual({ x: 0, y: 0, z: 0 })
    const accel = inertiaFromMotion({ velocity: { x: 3, y: 1, z: 0 }, previousVelocity: { x: 1, y: 0, z: 0 }, dt: 0.5, gain: 2 })
    expect(accel.x).toBeCloseTo(8)
    expect(accel.y).toBeCloseTo(4)
  })
  it('is safe with a zero timestep', () => {
    const value = inertiaFromMotion({ velocity: { x: 1, y: 0, z: 0 }, previousVelocity: { x: 0, y: 0, z: 0 }, dt: 0 })
    expect(Number.isFinite(value.x)).toBe(true)
  })
})

describe('fabric anisotropy', () => {
  const hanging = (n = 5, spacing = 0.25) => {
    const vertices: number[] = []
    for (let row = 0; row < n; row++) for (let column = 0; column < n; column++) {
      vertices.push(column * spacing, -row * spacing, 0)
    }
    const indices: number[] = []
    for (let row = 0; row < n - 1; row++) for (let column = 0; column < n - 1; column++) {
      const a = row * n + column, b = a + 1, c = a + n, d = c + 1
      indices.push(a, c, b, b, c, d)
    }
    return { vertices, indices }
  }
  const meanEdge = (result: Float32Array, n: number, horizontal: boolean) => {
    let total = 0, count = 0
    for (let row = 0; row < n; row++) for (let column = 0; column < n; column++) {
      const neighbour = horizontal ? column + 1 : row + 1
      if (horizontal ? column + 1 >= n : row + 1 >= n) continue
      const a = row * n + column
      const b = horizontal ? a + 1 : a + n
      total += Math.hypot(
        result[b * 3] - result[a * 3],
        result[b * 3 + 1] - result[a * 3 + 1],
        result[b * 3 + 2] - result[a * 3 + 2],
      )
      count += 1
    }
    return total / Math.max(1, count)
  }

  it('stretches along the warp more than the weft when anisotropic', () => {
    const { vertices, indices } = hanging()
    const options = { isPinned: (_index: number, point: { y: number }) => point.y > -1e-6, steps: 30, iterations: 8, gravity: 9.81 }
    const isotropic = relaxCloth(vertices, indices, { ...options, anisotropy: 0 })
    const anisotropic = relaxCloth(vertices, indices, { ...options, anisotropy: 0.9 })
    // Isotropic weave stretches both directions alike.
    expect(meanEdge(isotropic, 5, true)).toBeCloseTo(meanEdge(isotropic, 5, false), 1)
    // Anisotropic weave: vertical (warp) edges stretch, horizontal (weft) stay taut.
    expect(meanEdge(anisotropic, 5, false)).toBeGreaterThan(meanEdge(anisotropic, 5, true))
    expect(meanEdge(anisotropic, 5, true)).toBeLessThan(meanEdge(isotropic, 5, true) + 1e-6)
  })

  it('stays deterministic with anisotropy', () => {
    const { vertices, indices } = hanging()
    const options = { isPinned: (_index: number, point: { y: number }) => point.y > -1e-6, steps: 12, gravity: 9.81, anisotropy: 0.5 }
    expect(relaxCloth(vertices, indices, options)).toEqual(relaxCloth(vertices, indices, options))
  })
})

describe('layer: multi-collision, friction, spin, budgets', () => {
  it('capsuleCollision keeps points outside a limb segment', () => {
    const collide = capsuleCollision({ x: 0, y: 0, z: 0 }, { x: 0, y: 1, z: 0 }, 0.05)
    const inside = collide({ x: 0.01, y: 0.5, z: 0 })
    expect(Math.hypot(inside.x - 0, inside.z - 0)).toBeGreaterThanOrEqual(0.055 - 1e-9)
    const outside = collide({ x: 0.2, y: 0.5, z: 0 })
    expect(outside).toEqual({ x: 0.2, y: 0.5, z: 0 })
  })

  it('compositeCollision applies torso ellipse and limb capsule together', () => {
    const collide = compositeCollision(
      ellipseCollision(0.1, 0.07),
      capsuleCollision({ x: 0.15, y: 0, z: 0 }, { x: 0.15, y: 1, z: 0 }, 0.04),
    )
    const p = collide({ x: 0.15, y: 0.5, z: 0 })
    expect(Math.hypot(p.x - 0.15, p.z)).toBeGreaterThanOrEqual(0.045 - 1e-9)
  })

  it('separateClothLayers pushes an upper layer out of the lower layer shell', () => {
    const lower = [0, 0, 0, 1, 0, 0]
    const upper = [0.002, 0.001, 0, 1, 0.002, 0]
    const separated = separateClothLayers(upper, lower, { gap: 0.012, stiffness: 1 })
    const d0 = Math.hypot(separated[0] - 0, separated[1] - 0, separated[2] - 0)
    expect(d0).toBeCloseTo(0.012, 4)
    expect(upper[0]).toBe(0.002)
    const far = separateClothLayers([5, 5, 5], lower, { gap: 0.012 })
    expect(Array.from(far)).toEqual([5, 5, 5])
  })

  it('friction stops a vertex sliding across a collider boundary', () => {
    // One vertex starts inside the body ellipse; the collider pushes it
    // outside each step. With friction the correction is remembered, so the
    // vertex stays clamped just outside; without it the position keeps
    // re-integrating back inside.
    const collide = ellipseCollision(0.05, 0.05)
    const single = [0, 0.5, 0]
    const grippy = relaxCloth(single, [], { steps: 3, gravity: 0, dt: 1 / 60, collide })
    const grippyF = relaxCloth(single, [], { steps: 3, gravity: 0, dt: 1 / 60, collide, friction: 1 })
    const slick = relaxCloth(single, [], { steps: 3, gravity: 0, dt: 1 / 60, collide })
    expect(grippyF[0]).toBeGreaterThanOrEqual(0.05 - 1e-9)
    expect(grippyF[0]).toBeLessThan(slick[0])
  })

  it('spin swings free vertices tangentially on a turn', () => {
    const { vertices, indices } = grid(3)
    const pinned = (_i: number, p: { y: number }) => p.y === 0
    const still = relaxCloth(vertices, indices, { isPinned: pinned, steps: 15, gravity: 0 })
    const spun = relaxCloth(vertices, indices, { isPinned: pinned, steps: 15, gravity: 0, spin: { rate: 40, centerX: 0.1, centerZ: 0.1 } })
    // A free vertex off the spin centre drifts in x/z under the tangential acceleration.
    const freeIndex = 3
    const [sx, sz] = [still[freeIndex * 3], still[freeIndex * 3 + 2]]
    const [px, pz] = [spun[freeIndex * 3], spun[freeIndex * 3 + 2]]
    expect(Math.hypot(px - sx, pz - sz)).toBeGreaterThan(0.005)
  })

  it('clothBudgetFor downgrades large / low-power cloth and frame-skips', () => {
    expect(clothBudgetFor({ vertexCount: 200 }).quality).toBe('balanced')
    expect(clothBudgetFor({ vertexCount: 2000 }).quality).toBe('low')
    expect(clothBudgetFor({ vertexCount: 2000 }).frameSkip).toBe(2)
    const low = clothBudgetFor({ vertexCount: 300, quality: 'high', lowPower: true })
    expect(low.quality).toBe('balanced')
    expect(shouldRunClothFrame(0, low)).toBe(true)
    expect(shouldRunClothFrame(1, clothBudgetFor({ vertexCount: 2000 }))).toBe(false)
    expect(shouldRunClothFrame(2, clothBudgetFor({ vertexCount: 2000 }))).toBe(true)
  })
})
