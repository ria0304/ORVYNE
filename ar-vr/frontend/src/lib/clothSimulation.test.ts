import { describe, expect, it } from 'vitest'
import { edgeList, ellipseCollision, relaxCloth } from './clothSimulation'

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
})
