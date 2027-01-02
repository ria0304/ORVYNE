import { describe, expect, it } from 'vitest'
import type { NpcLifeState, NpcMemory } from './npcLifeApi'
import { activityLabel, journeyEta, memoryLine, presentationSummary } from './npcLifeApi'

const memory = (source: NpcMemory['source'], content: string): NpcMemory => ({
  id: 'm1',
  kind: 'social',
  content,
  importance: 0.5,
  source,
  day: 1,
})

describe('memoryLine', () => {
  it('states witnessed memories as lived experience', () => {
    expect(memoryLine(memory('witnessed', 'The fountain broke'))).toBe('The fountain broke')
  })

  it('never claims a rumour as first-hand', () => {
    expect(memoryLine(memory('rumour', 'The fountain broke'))).toBe('I heard a rumour that the fountain broke')
    expect(memoryLine(memory('told', 'The fountain broke'))).toBe('Someone told me the fountain broke')
    expect(memoryLine(memory('inferred', 'The fountain broke'))).toBe('I gathered that the fountain broke')
  })

  it('returns an empty string for empty content', () => {
    expect(memoryLine(memory('witnessed', '   '))).toBe('')
  })
})

describe('activityLabel', () => {
  it('humanises snake-case activities', () => {
    expect(activityLabel('serve_customers')).toBe('Serve customers')
    expect(activityLabel('')).toBe('Idle')
  })
})

describe('journeyEta', () => {
  it('returns remaining minutes', () => {
    expect(journeyEta({ minutes: 12, elapsed: 5 })).toBe(7)
    expect(journeyEta({ minutes: 12 })).toBe(12)
  })

  it('never goes negative and handles missing journeys', () => {
    expect(journeyEta({ minutes: 3, elapsed: 10 })).toBe(0)
    expect(journeyEta(null)).toBeNull()
    expect(journeyEta({ started: false })).toBeNull()
  })
})

describe('presentationSummary', () => {
  it('summarises the parts the renderer needs', () => {
    const npc = {
      npc_id: 'lumi',
      name: 'Lumi',
      archetype: 'resident',
      version: 1,
      personality: {},
      needs: {},
      emotions: {},
      mood: 0.2,
      dominant_emotion: 'happiness',
      expression: { felt: 'happiness', intensity: 0.6, shown: 'happiness', hidden: false },
      current_activity: 'shop',
      current_place: 'market',
      routine_now: { activity: 'shop', place: 'market', day_kind: 'weekday' },
      last_decision: {
        activity: 'shop',
        place: 'market',
        score: 1.2,
        changed: true,
        committed: false,
        reason: 'need +0.80',
        at: 1,
        candidates: [],
      },
      simulated_until: 1,
      memory_count: 0,
      top_memories: [],
    } satisfies NpcLifeState
    expect(presentationSummary(npc)).toEqual({
      place: 'market',
      activity: 'Shop',
      mood: 0.2,
      expression: 'happiness',
      decisionReason: 'need +0.80',
    })
  })
})
