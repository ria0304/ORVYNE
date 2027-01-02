import { beforeEach, describe, expect, it } from 'vitest'
import { clearNpcWorldEvents, recentNpcWorldEvents, recordNpcWorldEvent } from './npcWorldEvents'

describe('NPC world events', () => {
  beforeEach(() => clearNpcWorldEvents())

  it('records, de-duplicates and bounds meaningful moments', () => {
    recordNpcWorldEvent({ kind: 'purchase', label: 'bought a gold ring', day: 2 })
    recordNpcWorldEvent({ kind: 'purchase', label: 'bought a gold ring', day: 2 })
    expect(recentNpcWorldEvents()).toHaveLength(1)
    for (let index = 0; index < 12; index += 1) {
      recordNpcWorldEvent({ kind: 'home', label: `placed a lamp ${index}`, day: 3 })
    }
    expect(recentNpcWorldEvents()).toHaveLength(8)
  })

  it('rejects empty labels and exposes the newest slice', () => {
    recordNpcWorldEvent({ kind: 'home', label: '   ' })
    recordNpcWorldEvent({ kind: 'festival', label: 'danced at the winter gala', day: 27 })
    expect(recentNpcWorldEvents(1)[0].label).toBe('danced at the winter gala')
  })
})
