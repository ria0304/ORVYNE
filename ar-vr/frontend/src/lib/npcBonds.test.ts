import { describe, expect, it } from 'vitest'
import { bondHearts, bondLabel, bondLevel, latestMilestoneLabel } from './npcBonds'

describe('NPC bond presentation', () => {
  it('maps relationship kinds to bounded hearts', () => {
    expect(bondLabel('close_friend')).toBe('Close friend')
    expect(bondLevel('stranger')).toBe(1)
    expect(bondLevel('friend')).toBe(3)
    expect(bondHearts('close_friend')).toBe('♥♥♥♥♡')
    expect(bondHearts('enemy')).toBe('♡♡♡♡♡')
    expect(bondHearts('unknown-kind')).toBe('♥♡♡♡♡')
  })

  it('describes only the latest real milestone', () => {
    expect(latestMilestoneLabel([])).toBe('')
    expect(latestMilestoneLabel([{ kind: 'friend', day: 4.8 }])).toBe('Friend since day 4')
    expect(latestMilestoneLabel([{ kind: 'enemy' }])).toBe('Enemy')
  })
})
