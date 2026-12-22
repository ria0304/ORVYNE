import { describe, expect, it } from 'vitest'
import {
  arcadePhaseAt,
  arcadeZoneIsHit,
  CAFE_STEP_DURATION_MS,
  cafeOrderIsHit,
  cafeStepMessage,
  GARDEN_GROW_MS,
  gardenAct,
  gardenActionIsHit,
  tickGardenPlants,
  type GardenPlant,
} from './destinationMinigames'

describe('destination minigame rules', () => {
  it('sweeps the arcade marker across a 15 s triangle wave with a bounded gold zone', () => {
    expect(arcadePhaseAt(0)).toBe(0)
    expect(arcadePhaseAt(7500)).toBe(1)
    expect(arcadePhaseAt(15000)).toBe(0)
    expect(arcadePhaseAt(-7500)).toBe(1)
    expect(arcadeZoneIsHit(2999)).toBe(false)
    expect(arcadeZoneIsHit(3000)).toBe(true)
    expect(arcadeZoneIsHit(3750)).toBe(true)
    expect(arcadeZoneIsHit(4500)).toBe(true)
    expect(arcadeZoneIsHit(4501)).toBe(false)
    expect(arcadeZoneIsHit(11250)).toBe(true)
  })

  it('accepts cafe presses only inside the first half of an active step window', () => {
    expect(cafeOrderIsHit(0, 1000, 1500)).toBe(false)
    expect(cafeOrderIsHit(1, 1000, 999)).toBe(false)
    expect(cafeOrderIsHit(1, 1000, 1000)).toBe(true)
    expect(cafeOrderIsHit(1, 1000, 1000 + CAFE_STEP_DURATION_MS / 2 - 1)).toBe(true)
    expect(cafeOrderIsHit(1, 1000, 1000 + CAFE_STEP_DURATION_MS / 2)).toBe(false)
    expect(cafeOrderIsHit(1, 1000, 1000 + CAFE_STEP_DURATION_MS)).toBe(false)
    expect(cafeStepMessage(2, ['one', 'two', 'three'])).toBe('two')
    expect(cafeStepMessage(99, ['one', 'two'])).toBe('two')
    expect(cafeStepMessage(1, [])).toBe('')
  })

  it('grows watered plants through seed, growing and ready without skipping stages', () => {
    const plants = new Map<string, GardenPlant>([
      ['a', { stage: 'seed', progress: 0, watered: false }],
      ['b', { stage: 'seed', progress: 0, watered: true }],
    ])
    tickGardenPlants(plants, GARDEN_GROW_MS + 1)
    expect(plants.get('a')).toMatchObject({ stage: 'seed', watered: false })
    expect(plants.get('b')).toMatchObject({ stage: 'growing', watered: false })
    expect(gardenActionIsHit(plants)).toBe(false)
  })

  it('waters thirsty plants before harvesting, then re-seeds harvested plants', () => {
    const plants = new Map<string, GardenPlant>([
      ['a', { stage: 'seed', progress: 0, watered: false }],
      ['b', { stage: 'growing', progress: 0, watered: false }],
    ])
    expect(gardenAct(plants, 0)).toBe('watered')
    expect(plants.get('b')).toMatchObject({ watered: true })
    expect(gardenAct(plants, 1000)).toBe('watered')
    expect(plants.get('a')).toMatchObject({ watered: true })
    expect(gardenAct(plants, 1500)).toBe('none')
    tickGardenPlants(plants, 1000 + GARDEN_GROW_MS + 1)
    expect(plants.get('b')).toMatchObject({ stage: 'ready' })
    expect(gardenActionIsHit(plants)).toBe(true)
    expect(gardenAct(plants, 1000 + GARDEN_GROW_MS + 2)).toBe('harvested')
    expect(plants.get('b')).toMatchObject({ stage: 'seed', watered: false })
    expect(gardenActionIsHit(plants)).toBe(false)
  })
})
