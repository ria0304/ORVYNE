import { describe, expect, it } from 'vitest'
import {
  lunaBehaviourFactsFromWorld,
  lunaTargetForFacts,
  resolveLunaMode,
  type LunaBehaviourFacts,
} from './lunaBehaviour'

const facts = (activity: LunaBehaviourFacts['activity'], samePlace: boolean, distance: number): LunaBehaviourFacts =>
  ({ activity, samePlace, distance })

describe('Luna behaviour (A4)', () => {
  it('resolveLunaMode mirrors the backend rules', () => {
    expect(resolveLunaMode(facts('driving', false, 0))).toBe('ride')
    expect(resolveLunaMode(facts('venue', false, 0))).toBe('wait_at_threshold')
    expect(resolveLunaMode(facts('venue', true, 0))).toBe('follow_interior')
    expect(resolveLunaMode(facts('home', true, 0.2))).toBe('stay')
    expect(resolveLunaMode(facts('home', true, 2))).toBe('follow')
    expect(resolveLunaMode(facts('on_foot', false, 9))).toBe('approach')
    expect(resolveLunaMode(facts('on_foot', false, 1))).toBe('follow')
  })

  it('while the player is outside a venue Luna holds her position', () => {
    const venueFacts = facts('venue', false, 5)
    const target = lunaTargetForFacts(venueFacts, { x: 3, z: 4 }, { x: 0, z: 0 }, 0)
    expect(target).toEqual({ x: 3, z: 4 })
  })

  it('while inside the venue Luna follows at shoulder distance', () => {
    const venueFacts = facts('venue', true, 1)
    const target = lunaTargetForFacts(venueFacts, { x: 3, z: 4 }, { x: 0, z: 0 }, 0)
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
