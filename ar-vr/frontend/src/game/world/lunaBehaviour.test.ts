import { describe, expect, it } from 'vitest'
import {
  lunaBehaviourFactsFromWorld,
  lunaTargetForFacts,
  resolveLunaMode,
} from './lunaBehaviour'

describe('Luna behaviour (A4)', () => {
  it('resolveLunaMode mirrors the backend rules', () => {
    expect(resolveLunaMode({ activity: 'driving', samePlace: false, distance: 0 })).toBe('ride')
    expect(resolveLunaMode({ activity: 'venue', samePlace: false, distance: 0 })).toBe('wait_at_threshold')
    expect(resolveLunaMode({ activity: 'venue', samePlace: true, distance: 0 })).toBe('follow_interior')
    expect(resolveLunaMode({ activity: 'home', samePlace: true, distance: 0.2 })).toBe('stay')
    expect(resolveLunaMode({ activity: 'home', samePlace: true, distance: 2 })).toBe('follow')
    expect(resolveLunaMode({ activity: 'on_foot', samePlace: false, distance: 9 })).toBe('approach')
    expect(resolveLunaMode({ activity: 'on_foot', samePlace: false, distance: 1 })).toBe('follow')
  })

  it('while the player is outside a venue Luna holds her position', () => {
    const facts = { activity: 'venue', samePlace: false, distance: 5 }
    const target = lunaTargetForFacts(facts, { x: 3, z: 4 }, { x: 0, z: 0 }, 0)
    expect(target).toEqual({ x: 3, z: 4 })
  })

  it('while inside the venue Luna follows at shoulder distance', () => {
    const facts = { activity: 'venue', samePlace: true, distance: 1 }
    const target = lunaTargetForFacts(facts, { x: 3, z: 4 }, { x: 0, z: 0 }, 0)
    expect(Math.hypot(target.x - 0, target.z - 0)).toBeGreaterThan(0.5)
  })

  it('live world facts: driving / venue / home / lane', () => {
    expect(lunaBehaviourFactsFromWorld({
      driving: true, playerInsideVenue: false,
      player: { x: 0, z: 0 }, luna: { x: 0, z: 0 }, home: false,
    }).activity).toBe('driving')
    expect(lunaBehaviourFactsFromWorld({
      driving: false, playerInsideVenue: true,
      player: { x: 0, z: 0 }, luna: { x: 0, z: 0 }, home: false,
    })).toMatchObject({ activity: 'venue', samePlace: true })
    expect(lunaBehaviourFactsFromWorld({
      driving: false, playerInsideVenue: false,
      player: { x: 0, z: 0 }, luna: { x: 0, z: 0 }, home: true,
    }).activity).toBe('home')
    expect(lunaBehaviourFactsFromWorld({
      driving: false, playerInsideVenue: false,
      player: { x: 0, z: 0 }, luna: { x: 0, z: 0 }, home: false,
    }).activity).toBe('on_foot')
  })
})
