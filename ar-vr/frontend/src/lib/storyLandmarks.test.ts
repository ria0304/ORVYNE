import { describe, expect, it } from 'vitest'
import { storyTargetMatchesInteraction, storyTargetMatchesVenue } from './storyLandmarks'

describe('story landmark matching', () => {
  it('matches a destination objective to the venue the player entered', () => {
    expect(storyTargetMatchesVenue('food-markets', 'food-markets')).toBe(true)
    expect(storyTargetMatchesVenue('waterfront-archive', 'waterfront-residences')).toBe(true)
    expect(storyTargetMatchesVenue('gallery:triptych', 'art-galleries')).toBe(true)
    expect(storyTargetMatchesVenue('mountain:trailhead', 'mountain-retreats')).toBe(true)
  })

  it('does not match unrelated venues', () => {
    expect(storyTargetMatchesVenue('food-markets', 'orvyne-museum')).toBe(false)
    expect(storyTargetMatchesVenue('', 'orvyne-museum')).toBe(false)
  })

  it('matches an interaction objective to the object key or label', () => {
    expect(storyTargetMatchesInteraction('gallery:triptych', 'gallery:triptych-plaque', 'Triptych plaque')).toBe(true)
    expect(storyTargetMatchesInteraction('market:cooking-stall', 'cafe:market-stall', 'Market stall')).toBe(true)
    expect(storyTargetMatchesInteraction('museum:desk', 'cafe:menu', 'Menu board')).toBe(false)
  })
})
