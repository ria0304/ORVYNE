import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import type { WallCollider } from '../../lib/collision'
import { createPlayer, emptyInput, stepPlayer, type PlayerState } from '../../lib/player'
import {
  PLATFORM_BOXES, PLATFORM_STEP_UP, ROOF_TOP_Y, platformColliders, platformGroundAt,
} from './platforms'

const at = (x: number, z: number, y: number) => platformGroundAt(PLATFORM_BOXES, x, z, y)

describe('platformGroundAt', () => {
  it('returns street level below the step band (no teleport-up)', () => {
    expect(at(6.6, 12.5, 0)).toBe(0) // crate-a top 0.55 > 0 + 0.45
    expect(at(6.6, 11.0, 0)).toBe(0)
  })

  it('returns the top once feet enter the step band', () => {
    expect(at(6.6, 12.5, 0.1)).toBe(0.55)
    expect(at(6.6, 12.5, 3)).toBe(0.55)
  })

  it('returns 0 outside every rect and the highest applicable top inside overlaps', () => {
    expect(at(0, -20, 5)).toBe(0)
    // Roof rect overlaps the eaves board band at the east edge: roof wins.
    expect(at(5.3, 2.5, ROOF_TOP_Y)).toBe(ROOF_TOP_Y)
    expect(at(5.3, 2.5, 4.25)).toBe(4.25)
  })

  it('gates perimeter colliders below the step band', () => {
    const colliders: WallCollider[] = []
    platformColliders(PLATFORM_BOXES[0], colliders)
    expect(colliders).toHaveLength(4)
    for (const c of colliders) expect(c.yMax).toBeCloseTo(0.55 - PLATFORM_STEP_UP)
  })
})

function climbRig() {
  const colliders: WallCollider[] = []
  for (const p of PLATFORM_BOXES) if (p.id !== 'house-roof') platformColliders(p, colliders)
  // House east wall, gated as buildPlatforms leaves it after the roof pass.
  colliders.push({ ax: 5, az: 2, bx: 5, bz: 20, r: 0.16, yMax: ROOF_TOP_Y - PLATFORM_STEP_UP })
  const opts = {
    canJump: true, canSprint: false, canCrouch: false,
    groundHeight: (x: number, z: number, y: number) => platformGroundAt(PLATFORM_BOXES, x, z, y),
  }
  const run = (p: PlayerState, frames: number, input: ReturnType<typeof emptyInput>, dt = 1 / 60) => {
    for (let i = 0; i < frames; i++) stepPlayer(p, input, dt, opts, colliders)
  }
  const jumpLand = (p: PlayerState, topY: number) => {
    const rect = PLATFORM_BOXES.find(b => Math.abs(b.topY - topY) < 1e-9)
    for (let i = 0; i < 300; i++) {
      // Steer only until inside the target rect (a held-forward jump at walk
      // speed arcs ~4 m and would overshoot a 1.2 m crate — a human taps).
      const inside = rect
        ? p.position.x >= rect.minX && p.position.x <= rect.maxX &&
          p.position.z >= rect.minZ && p.position.z <= rect.maxZ
        : false
      const input = { ...emptyInput(), forward: !inside, jump: p.onGround && !inside }
      stepPlayer(p, input, 1 / 60, opts, colliders)
      if (p.onGround && Math.abs(p.position.y - topY) < 1e-6) return true
    }
    return false
  }
  return { colliders, opts, run, jumpLand }
}

describe('rooftop climb (simulated via stepPlayer)', () => {
  it('walks the whole east-side route to the roof', () => {
    const { run, jumpLand } = climbRig()
    const p = createPlayer(new THREE.Vector3(6.6, 0, 14.5))
    // Pacing north at ground level stops at crate-a's south face, y stays 0.
    run(p, 150, { ...emptyInput(), forward: true })
    expect(p.position.y).toBe(0)
    expect(p.position.z).toBeGreaterThan(13.1)
    // Fair jumps, one platform at a time.
    expect(jumpLand(p, 0.55)).toBe(true) // crate-a
    // Walking north on crate-a is blocked by crate-b until the player jumps.
    run(p, 90, { ...emptyInput(), forward: true })
    expect(p.position.y).toBeCloseTo(0.55)
    expect(p.position.z).toBeGreaterThan(11.6)
    expect(jumpLand(p, 1.1)).toBe(true) // crate-b
    expect(jumpLand(p, 1.9)).toBe(true) // stone ledge
    expect(jumpLand(p, 2.7)).toBe(true) // planter ledge
    expect(jumpLand(p, 3.5)).toBe(true) // gutter plank
    expect(jumpLand(p, 4.25)).toBe(true) // eaves board
    // Turn west over the house east wall and land on the roof slab.
    p.yaw = Math.PI / 2
    expect(jumpLand(p, ROOF_TOP_Y)).toBe(true)
    expect(p.position.x).toBeLessThan(5.5)
    // Walk the roof toward the back (chimney/chest end) staying at roof level.
    p.yaw = Math.PI
    run(p, 240, { ...emptyInput(), forward: true })
    expect(p.position.y).toBeCloseTo(ROOF_TOP_Y)
    expect(p.position.z).toBeGreaterThan(17)
  })

  it('does not tunnel through a crate on a long fall', () => {
    const { opts, colliders } = climbRig()
    const p = createPlayer(new THREE.Vector3(6.6, 8, 12.5))
    p.onGround = false
    for (let i = 0; i < 40; i++) stepPlayer(p, emptyInput(), 0.1, opts, colliders)
    expect(p.position.y).toBeCloseTo(0.55)
    expect(p.onGround).toBe(true)
  })

  it('step-up assist: a 0.4 m ledge can be walked onto', () => {
    const low = [{ id: 'low', minX: 0, maxX: 2, minZ: -1, maxZ: 1, topY: 0.4 }]
    const colliders: WallCollider[] = []
    platformColliders(low[0], colliders)
    const opts = {
      canJump: true, canSprint: false, canCrouch: false,
      groundHeight: (x: number, z: number, y: number) => platformGroundAt(low, x, z, y),
    }
    const p = createPlayer(new THREE.Vector3(1, 0, 3))
    for (let i = 0; i < 150; i++) {
      stepPlayer(p, { ...emptyInput(), forward: true }, 1 / 60, opts, colliders)
      if (Math.abs(p.position.y - 0.4) < 1e-6 && p.position.z > -1 && p.position.z < 1) break
    }
    expect(p.position.y).toBeCloseTo(0.4)
    expect(p.position.z).toBeLessThan(1)
    expect(p.position.z).toBeGreaterThan(-1)
    expect(p.position.z).toBeLessThan(1)
  })
})
