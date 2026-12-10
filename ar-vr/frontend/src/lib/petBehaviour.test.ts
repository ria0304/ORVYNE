import { describe, expect, it } from 'vitest'
import type { WallCollider } from './collision'
import {
  PET_RADIUS, PET_WANDER_RADIUS, createPetBehaviour, petWanderTarget, stepPetBehaviour,
} from './petBehaviour'

const wall = (ax: number, az: number, bx: number, bz: number, r = 0.12): WallCollider => ({ ax, az, bx, bz, r })

const anchor = { x: 0, z: 0 }

function step(petId: string, state: ReturnType<typeof createPetBehaviour>, overrides: Partial<Parameters<typeof stepPetBehaviour>[2]> = {}) {
  return stepPetBehaviour(petId, state, {
    owner: anchor, anchor, colliders: [], dt: 1 / 60, time: 0, mood: 'content', restingSpot: null,
    ...overrides,
  })
}

describe('petWanderTarget', () => {
  it('is deterministic and stays inside the wander radius', () => {
    const a = petWanderTarget('pet_1', 4, anchor)
    const b = petWanderTarget('pet_1', 4, anchor)
    expect(a).toEqual(b)
    for (let decision = 0; decision < 50; decision++) {
      const target = petWanderTarget('pet_1', decision, { x: 3, z: -2 })
      expect(Math.hypot(target.x - 3, target.z + 2)).toBeLessThanOrEqual(PET_WANDER_RADIUS + 1e-9)
    }
    expect(petWanderTarget('pet_2', 4, anchor)).not.toEqual(a)
  })
})

describe('stepPetBehaviour', () => {
  it('follows the owner when left far behind', () => {
    let state = createPetBehaviour(0, 0)
    const modes = new Set<string>()
    for (let i = 0; i < 120; i++) {
      const result = step('pet_1', state, { owner: { x: 20, z: 0 }, time: i / 60 })
      state = result.state
      modes.add(result.mode)
    }
    expect(modes.has('follow')).toBe(true)
    expect(Math.hypot(state.x - 20, state.z)).toBeLessThan(10)
  })

  it('wanders near home while the owner is close', () => {
    let state = createPetBehaviour(0.5, 0.5)
    for (let i = 0; i < 600; i++) {
      state = step('pet_1', state, { time: i / 60 }).state
      expect(Math.hypot(state.x, state.z)).toBeLessThan(PET_WANDER_RADIUS + 4)
    }
    expect(state.decision).toBeGreaterThan(0)
  })

  it('rests at a cosy spot when sleepy', () => {
    let state = createPetBehaviour(0, 0)
    const spot = { x: 3, z: 0 }
    let mode = ''
    for (let i = 0; i < 240; i++) {
      const result = step('pet_1', state, { mood: 'sleepy', restingSpot: spot, time: i / 60 })
      state = result.state
      mode = result.mode
    }
    expect(['rest', 'idle']).toContain(mode)
    expect(Math.hypot(state.x - spot.x, state.z - spot.z)).toBeLessThan(1)
  })

  it('does not rest without a spot', () => {
    const result = step('pet_1', createPetBehaviour(0, 0), { mood: 'sleepy', restingSpot: null, owner: { x: 20, z: 0 } })
    expect(result.mode).toBe('follow')
  })

  it('never walks through a wall between it and the owner', () => {
    const blockers = [wall(-6, 2, 6, 2)]
    let state = createPetBehaviour(0, 0)
    for (let i = 0; i < 300; i++) {
      state = step('pet_1', state, { owner: { x: 0, z: 6 }, colliders: blockers, time: i / 60 }).state
      if (Math.abs(state.x) < 6 && state.z > 2) {
        expect(state.z).toBeGreaterThanOrEqual(2 + PET_RADIUS + 0.12 - 0.05)
      }
    }
  })

  it('ignores non-finite frame times', () => {
    const result = step('pet_1', createPetBehaviour(0, 0), { dt: Number.NaN, owner: { x: 5, z: 0 } })
    expect(Number.isFinite(result.state.x)).toBe(true)
  })
})
