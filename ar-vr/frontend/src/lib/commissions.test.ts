import { describe, expect, it } from 'vitest'
import { formatCommissionReward } from './commissions'

describe('commissions helpers', () => {
  it('formats XP and cosmetic rewards cleanly', () => {
    expect(formatCommissionReward({ pillar: 'stylist', xp: 30, cosmetics: ['lamp-moonlight'] }))
      .toBe('+30 stylist XP · Unlock lamp-moonlight')
    expect(formatCommissionReward({})).toBe('Progression reward')
  })
})
