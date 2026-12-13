import { describe, expect, it } from 'vitest'
import { STARTER_LOOKS, canSubmit, lookById, metersBetween, objectiveFor } from './mission'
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
  it('walks the objective through availability, styling and travel', () => {
    expect(objectiveFor(null, false)).toBe('Explore ORVYNE Lane')
    expect(objectiveFor(mission('available'), false)).toBe('Talk to Luna')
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
