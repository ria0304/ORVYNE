import { describe, expect, it } from 'vitest'
import { normalizeAgent, normalizeAgentBrief, normalizeAgents } from './agents'

describe('normalizeAgent', () => {
  it('accepts a valid agent and drops unknown fields', () => {
    const agent = normalizeAgent({
      key: 'fashion', title: 'Fashion agent', description: 'Wardrobe help',
      domains: ['wardrobe', 'tryon'], tools: ['get_wardrobe'], secret: 'ignored',
    })!
    expect(agent).toEqual({
      key: 'fashion', title: 'Fashion agent', description: 'Wardrobe help',
      domains: ['wardrobe', 'tryon'], tools: ['get_wardrobe'],
    })
  })

  it('rejects agents without identity', () => {
    expect(normalizeAgent(null)).toBeNull()
    expect(normalizeAgent({ key: '', title: 'x' })).toBeNull()
    expect(normalizeAgent({ key: 'x', title: '  ' })).toBeNull()
  })

  it('filters lists and non-string entries', () => {
    const list = normalizeAgents([
      { key: 'a', title: 'A', domains: ['home', 42, null] },
      { key: 'b', title: 'B' },
      { title: 'missing key' },
    ])
    expect(list.map(agent => agent.key)).toEqual(['a', 'b'])
    expect(list[0].domains).toEqual(['home'])
    expect(normalizeAgents('nope')).toEqual([])
  })
})

describe('normalizeAgentBrief', () => {
  it('normalises context slices, tools and highlights', () => {
    const brief = normalizeAgentBrief({
      agent: { key: 'organiser', title: 'Organisation agent' },
      generated_at: '2026-12-10T12:00:00Z',
      context: {
        memory: { status: 'available', source: 'gateway-db', error: null },
        broken: 'not an object',
      },
      tools: [
        { name: 'get_reminders', ok: true, error: null },
        { name: 'get_pets', ok: false, error: 'unavailable' },
        { ok: true },
      ],
      highlights: ['1 pending reminder.', 42],
      unavailable: ['get_pets: unavailable'],
    })!
    expect(brief.agent.key).toBe('organiser')
    expect(brief.context.memory.status).toBe('available')
    expect(brief.context.broken).toBeUndefined()
    expect(brief.tools.map(tool => tool.name)).toEqual(['get_reminders', 'get_pets'])
    expect(brief.tools[1].ok).toBe(false)
    expect(brief.highlights).toEqual(['1 pending reminder.'])
    expect(brief.unavailable).toEqual(['get_pets: unavailable'])
  })

  it('requires a valid agent', () => {
    expect(normalizeAgentBrief({ highlights: ['x'] })).toBeNull()
    expect(normalizeAgentBrief(null)).toBeNull()
  })
})
