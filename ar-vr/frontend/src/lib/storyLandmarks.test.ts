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
    // Strict multi-word rule: 'cooking' is absent from both key and label,
    // so this no longer matches on the two coincidental tokens (the old
    // >=2 rule let it through). The market stall matches its own name.
    expect(storyTargetMatchesInteraction('market:cooking-stall', 'cafe:market-stall', 'Market stall')).toBe(false)
    expect(storyTargetMatchesInteraction('market:stall', 'cafe:market-stall', 'Market stall')).toBe(true)
    expect(storyTargetMatchesInteraction('museum:desk', 'cafe:menu', 'Menu board')).toBe(false)
  })

  it('matches a one-word target with its single token', () => {
    expect(storyTargetMatchesInteraction('bench', 'mountain:bench', 'Summit bench')).toBe(true)
    expect(storyTargetMatchesInteraction('bench', 'mountain:summit-shelter', 'Summit shelter')).toBe(false)
    expect(storyTargetMatchesInteraction('npc', 'lane:mara', 'Mara')).toBe(false)
  })

  it('does not advance on an unrelated interaction sharing one token', () => {
    // 'gallery' matches but 'triptych' does not — multi-word stays strict.
    expect(storyTargetMatchesInteraction('gallery:triptych', 'gallery:portrait', 'Gallery portrait')).toBe(false)
    expect(storyTargetMatchesInteraction('waterfront:desk', 'waterfront:ledger', 'Ledger page')).toBe(false)
  })

  it('supports short targets', () => {
    expect(storyTargetMatchesInteraction('rk', 'lane:rk-sign', 'RK sign')).toBe(true)
  })
})
