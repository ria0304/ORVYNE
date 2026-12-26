import { describe, expect, it } from 'vitest'
import {
  MISSION_LOCATIONS, STARTER_LOOKS, activeMissionFor, atMissionSpot, breakdownHints, canSubmit,
  locationForMission, locationIdNear, lookById, metersBetween, missionDistanceM, objectiveFor,
} from './mission'
import type { Mission } from './types'

const mission = (status: Mission['status']): Mission => ({
  id: 'lane-welcome',
  title: 'First Impression',
  giver: 'Luna',
  description: 'Meet Ines.',
  dress_code: 'Warm neutrals, smart casual',
  theme: 'warm neutrals',
  location_id: 'neighbour-studio',
  location_label: 'Studio 12 · ORVYNE Lane',
  status,
  step: status === 'available' ? 0 : 1,
  stars: null,
  score: null,
  objectives: [],
})

describe('mission state helpers', () => {
  it('has a presenting spot for every destination-located mission', () => {
    // Pack 3.2 side-chain missions live at destination venues; without a spot
    // missionDistanceM() is null there and the look can never be presented.
    for (const destinationId of ['mountain-retreats', 'orvyne-beach', 'botanical-gardens', 'entertainment-complex', 'cultural-festivals']) {
      expect(MISSION_LOCATIONS[destinationId], destinationId).toBeDefined()
      const located = { ...mission('accepted'), location_id: destinationId, location_label: destinationId }
      const spot = MISSION_LOCATIONS[destinationId]
      expect(atMissionSpot(spot.x, spot.z, located)).toBe(true)
      expect(locationForMission(located).label).toBe(spot.label)
    }
  })


  it('walks the objective through availability, styling and travel', () => {
    expect(objectiveFor(null, false)).toBe('Explore ORVYNE Lane')
    expect(objectiveFor(mission('available'), false)).toContain('First Impression')
    expect(objectiveFor(mission('accepted'), false)).toBe('Pick a look at the mirror')
    expect(objectiveFor(mission('accepted'), true)).toContain('Studio 12')
    expect(objectiveFor(mission('completed'), true)).toContain('complete')
  })

  it('only allows submission when accepted, styled and at the studio', () => {
    expect(canSubmit(mission('accepted'), true, true)).toBe(true)
    expect(canSubmit(mission('accepted'), true, false)).toBe(false)
    expect(canSubmit(mission('accepted'), false, true)).toBe(false)
    expect(canSubmit(mission('available'), true, true)).toBe(false)
    expect(canSubmit(mission('completed'), true, true)).toBe(false)
    expect(canSubmit(null, true, true)).toBe(false)
  })

  it('only counts the player at the mission stage within the present radius', () => {
    const studio = MISSION_LOCATIONS['neighbour-studio']
    expect(atMissionSpot(studio.x, studio.z, mission('accepted'))).toBe(true)
    expect(atMissionSpot(studio.x + 6, studio.z, mission('accepted'))).toBe(true)
    expect(atMissionSpot(studio.x + 7, studio.z, mission('accepted'))).toBe(false)
    expect(atMissionSpot(0, 9, mission('accepted'))).toBe(false)
    expect(missionDistanceM(studio.x, studio.z, mission('accepted'))).toBe(0)
    expect(missionDistanceM(0, 0, null)).toBeNull()
  })

  it('measures distance in whole metres', () => {
    expect(metersBetween(0, 9, 0, -22)).toBe(31)
    expect(metersBetween(3, 4, 0, 0)).toBe(5)
    expect(metersBetween(0, 0, 0, 0)).toBe(0)
  })

  it('starter looks are complete wearable outfits with unique ids', () => {
    const ids = new Set<string>()
    for (const look of STARTER_LOOKS) {
      expect(ids.has(look.id)).toBe(false)
      ids.add(look.id)
      expect(look.items.length).toBeGreaterThanOrEqual(3)
      expect(lookById(look.id)).toBe(look)
      for (const item of look.items) {
        expect(item.name.length).toBeGreaterThan(0)
        expect(item.color).toMatch(/^#[0-9a-f]{6}$/i)
      }
    }
    expect(lookById('does-not-exist')).toBeNull()
  })
})


describe('pack3 mission engine helpers', () => {
  const base = mission('accepted')

  it('explains locked missions instead of inviting them', () => {
    const locked = { ...mission('available'), locked_reason: 'Complete “First Impression” first' }
    expect(objectiveFor(locked, false)).toContain('locked')
    expect(objectiveFor(locked, false)).toContain('Complete')
  })

  it('has world points for every mission location id used by the backend data', () => {
    for (const id of ['neighbour-studio', 'lane-cafe', 'lane-boutique', 'home-mirror']) {
      expect(MISSION_LOCATIONS[id]).toBeTruthy()
    }
    expect(locationForMission(base).label).toBe('Studio 12')
    expect(locationForMission({ ...base, location_id: 'lane-cafe' }).label).toContain('café')
    expect(locationForMission(null).label).toBe('Studio 12')
  })

  it('names the nearest location for talk context, else the lane', () => {
    expect(locationIdNear(0, -21).id).toBe('neighbour-studio')
    expect(locationIdNear(6.5, -12).id).toBe('lane-cafe')
    expect(locationIdNear(40, 40).id).toBe('lane')
  })

  it('prefers the accepted mission, then the next unlocked available one', () => {
    const available = mission('available')
    const accepted = mission('accepted')
    const locked = { ...mission('available'), id: 'cafe-colours', locked_reason: 'Complete first' }
    expect(activeMissionFor([available, accepted])?.status).toBe('accepted')
    expect(activeMissionFor([locked, available])?.id).toBe('lane-welcome')
    expect(activeMissionFor([locked])).toBeNull()
    expect(activeMissionFor([])).toBeNull()
  })

  it('turns score breakdowns into learner hints', () => {
    const hints = breakdownHints({
      total: 80,
      stars: 3,
      theme: 'warm neutrals',
      judge: 'local-deterministic',
      body_neutral: true,
      breakdown: { theme: 95, harmony: 58, occasion: 40, originality: 88 },
    })
    const byKey = Object.fromEntries(hints.map(h => [h.key, h]))
    expect(byKey.theme.hint).toContain('+ theme match')
    expect(byKey.occasion.positive).toBe(false)
    expect(byKey.occasion.hint).toContain('occasion fit mismatch')
    expect(hints).toHaveLength(4)
  })
})
