import { describe, expect, it } from 'vitest'
import {
  floorElevation, floorSlabBoxes, furnitureFloorY, homeFloorPlatforms,
  normalizeFloors, stairPlatformBoxes,
} from './homeFloors'
import { platformGroundAt } from './platforms'
import type { HomeFloor, HomeVerticalLink } from '../state/types'

const floors: HomeFloor[] = [
  { id: 'floor-0', label: 'Ground floor', elevation: 0, height: 3 },
  { id: 'floor-1', label: 'Upper floor', elevation: 3, height: 3 },
]
const stairs: HomeVerticalLink = { id: 'stairs-0-1', kind: 'stairs', from_floor: 'floor-0', to_floor: 'floor-1', x: 7.2, z: 1 }

describe('homeFloors', () => {
  it('normalizes legacy and valid floor sets, rejecting malformed ones to ground-only', () => {
    expect(normalizeFloors(undefined)).toEqual([{ id: 'floor-0', label: 'Ground floor', elevation: 0, height: 3 }])
    expect(normalizeFloors(floors)).toHaveLength(2)
    expect(normalizeFloors([{ id: 'floor-0', label: 'x', elevation: 2, height: 3 }])).toHaveLength(1)
    expect(normalizeFloors([
      { id: 'floor-0', label: 'x', elevation: 0, height: 3 },
      { id: 'floor-1', label: 'y', elevation: 1, height: 3 },
    ])).toHaveLength(1)
  })

  it('resolves elevations and furniture heights from the saved plan', () => {
    expect(floorElevation(floors, 'floor-1')).toBe(3)
    expect(floorElevation(floors, 'nope')).toBe(0)
    const rooms = [{ id: 'loft', floor_id: 'floor-1' }]
    expect(furnitureFloorY({ room_id: 'loft' }, rooms, floors)).toBe(3)
    expect(furnitureFloorY({ room_id: 'loft', floor_id: 'floor-0' }, rooms, floors)).toBe(0)
    expect(furnitureFloorY({ room_id: 'unknown' }, rooms, floors)).toBe(0)
  })

  it('builds ascending stair treads the player can walk up step by step', () => {
    const steps = stairPlatformBoxes(stairs, floors)
    expect(steps.length).toBeGreaterThanOrEqual(7)
    expect(steps[0].topY).toBeLessThanOrEqual(0.45)
    expect(steps[steps.length - 1].topY).toBeCloseTo(3)
    // Each tread is reachable from the previous surface within STEP_UP.
    let feet = 0
    for (const step of steps) {
      expect(step.topY).toBeLessThanOrEqual(feet + 0.45)
      feet = step.topY
    }
  })

  it('cuts the stair well out of the upper slab', () => {
    const slabs = floorSlabBoxes(floors, [stairs])
    expect(slabs.length).toBeGreaterThan(0)
    const last = steps_last(stairs)
    // No slab covers the well centre (last tread footprint): ground there
    // comes from the stair boxes, not the slab.
    const wellX = (last.minX + last.maxX) / 2
    const wellZ = (last.minZ + last.maxZ) / 2
    const covering = slabs.filter(slab => wellX >= slab.minX && wellX <= slab.maxX && wellZ >= slab.minZ && wellZ <= slab.maxZ)
    expect(covering).toHaveLength(0)
    // Floor away from the well stands at the upper elevation.
    const ground = platformGroundAt(slabs, slabs[0].minX + 0.1, slabs[0].minZ + 0.1, 3)
    expect(ground).toBe(3)
  })

  it('composes slabs, stairs and elevator landings into standable platforms', () => {
    const elevator: HomeVerticalLink = { id: 'lift-0-1', kind: 'elevator', from_floor: 'floor-0', to_floor: 'floor-1', x: 0.9, z: 6.8 }
    const platforms = homeFloorPlatforms(floors, [stairs, elevator])
    expect(platforms.some(box => box.id === 'lift-0-1-landing' && box.topY === 3)).toBe(true)
    expect(platforms.some(box => box.id.startsWith('stairs-0-1-step-'))).toBe(true)
    expect(homeFloorPlatforms(undefined, undefined)).toEqual([])
  })
})

function steps_last(link: HomeVerticalLink) {
  const steps = stairPlatformBoxes(link, floors)
  return steps[steps.length - 1]
}
