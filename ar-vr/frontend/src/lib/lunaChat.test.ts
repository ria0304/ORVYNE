import { describe, expect, it } from 'vitest'
import { lunaSourceLabel } from './lunaChat'

describe('lunaSourceLabel', () => {
  it('labels fixture-backed chats explicitly', () => {
    expect(lunaSourceLabel('mock', 'mock-fixture')).toBe('Mock fixture')
    expect(lunaSourceLabel(undefined, 'mock-fixture')).toBe('Mock fixture')
  })

  it('labels live WYA chats explicitly', () => {
    expect(lunaSourceLabel('live', 'wya-luna-router')).toBe('Live WYA Luna router')
  })

  it('labels OpenRouter and persisted history explicitly', () => {
    expect(lunaSourceLabel('live', 'wya-openrouter-luna-stylist')).toBe('OpenRouter Luna stylist')
    expect(lunaSourceLabel('live', 'wya-conversation-memory')).toBe('WYA conversation memory')
  })

  it('does not claim a source when it is unknown', () => {
    expect(lunaSourceLabel(undefined, undefined)).toBe('Unknown source')
  })
})

describe('Luna world zone', () => {
  it('maps mall levels to zones', async () => {
    const { mallZone } = await import('./lunaChat')
    expect(mallZone(0)).toBe('galleria-ground')
    expect(mallZone(1)).toBe('galleria-level-1')
    expect(mallZone(2)).toBe('galleria-level-2')
  })
})
