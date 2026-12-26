import { describe, expect, it } from 'vitest'
import { harmonyBadge, harmonyForRoom } from './harmony'

describe('harmony helpers', () => {
  it('returns tier metadata with fallback to tier 0', () => {
    expect(harmonyBadge(3).label).toBe('Signature Suite')
    expect(harmonyBadge(99).label).toBe('Unstyled')
  })

  it('finds room harmony by room_id', () => {
    const state = {
      home_harmony_avg: 72,
      rooms: [{ room_id: 'r1', room_function: 'wardrobe', score: 72, tier: 2, tier_label: 'Harmonious' }],
    }
    expect(harmonyForRoom(state, 'r1')?.tier).toBe(2)
    expect(harmonyForRoom(state, 'missing')).toBeNull()
  })
})
