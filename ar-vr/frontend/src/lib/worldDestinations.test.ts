import { describe, expect, it } from 'vitest'
import {
  DESTINATIONS, DESTINATION_CATEGORIES, destinationsByCategory, discoveryProgress,
  findDestination, suggestDestinations, travelOptions,
} from './worldDestinations'

describe('destination catalogue', () => {
  it('covers all four categories with unique ids', () => {
    const categories = new Set(DESTINATIONS.map(destination => destination.category))
    expect(categories).toEqual(new Set(Object.keys(DESTINATION_CATEGORIES)))
    expect(new Set(DESTINATIONS.map(destination => destination.id)).size).toBe(DESTINATIONS.length)
  })

  it('every destination has activities and interaction kinds', () => {
    for (const destination of DESTINATIONS) {
      expect(destination.activities.length).toBeGreaterThan(0)
      expect(destination.interactions.length).toBeGreaterThan(0)
      expect(destination.description.length).toBeGreaterThan(20)
    }
  })

  it('filters by category and finds by id', () => {
    expect(destinationsByCategory('cultural').every(destination => destination.category === 'cultural')).toBe(true)
    expect(findDestination('waterfront-residences')?.name).toContain('Waterfront')
    expect(findDestination('missing')).toBeUndefined()
  })

  it('lists every other destination as a travel option', () => {
    const options = travelOptions('orvyne-museum')
    expect(options).toHaveLength(DESTINATIONS.length - 1)
    expect(options.some(destination => destination.id === 'orvyne-museum')).toBe(false)
    expect(travelOptions('orvyne-museum', 'cultural').every(destination => destination.category === 'cultural')).toBe(true)
    expect(travelOptions(null)).toHaveLength(DESTINATIONS.length)
    expect(travelOptions('orvyne-museum', undefined, 'waterfront').map(destination => destination.id)).toEqual(['waterfront-residences'])
    expect(travelOptions('orvyne-museum', undefined, 'no-such-place')).toHaveLength(0)
  })
})

describe('discovery', () => {
  it('computes overall and per-category progress', () => {
    const progress = discoveryProgress([
      { destination_id: 'waterfront-residences' },
      { destination_id: 'orvyne-museum' },
      { destination_id: 'not-a-destination' },
    ])
    expect(progress.discovered).toBe(2)
    expect(progress.total).toBe(DESTINATIONS.length)
    expect(progress.byCategory.residential.discovered).toBe(1)
    expect(progress.byCategory.cultural.discovered).toBe(1)
    expect(progress.percent).toBeGreaterThan(0)
  })

  it('suggests unvisited indoor destinations matching an activity', () => {
    const suggestions = suggestDestinations({
      indoor: true,
      activities: ['exhibition'],
      visited: ['orvyne-museum'],
      limit: 3,
    })
    expect(suggestions).toHaveLength(3)
    expect(suggestions[0].indoor).toBe(true)
    expect(suggestions.every(destination => destination.id !== 'orvyne-museum')).toBe(true)
  })

  it('is deterministic', () => {
    const first = suggestDestinations({ activities: ['photograph'] }).map(destination => destination.id)
    const second = suggestDestinations({ activities: ['photograph'] }).map(destination => destination.id)
    expect(first).toEqual(second)
  })
})
