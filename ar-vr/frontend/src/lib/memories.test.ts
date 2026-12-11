import { describe, expect, it } from 'vitest'
import {
  dayLabel, filterMemories, formatMemoryTime, groupByDay, normalizeFavourite, normalizeMemories,
  normalizeMemory, snapshotFor, sourceLabel, type MemoryEntry,
} from './memories'

const NOW = new Date(2026, 11, 10, 15, 0, 0) // local time

const entry = (overrides: Partial<MemoryEntry> = {}): MemoryEntry => ({
  memoryId: 'activity:one',
  source: 'activity',
  title: 'Placed furniture',
  at: new Date(2026, 11, 10, 12, 0, 0).toISOString(),
  detail: { furniture_type: 'sofa' },
  ref: { kind: 'furniture_placed' },
  ...overrides,
})

describe('normalizeMemory', () => {
  it('accepts a valid API row', () => {
    const memory = normalizeMemory({
      memory_id: 'pet:3', source: 'pet', title: 'Biscuit was fed',
      at: '2026-12-10T09:00:00+00:00', detail: { pet_id: 'pet_1' }, ref: { action: 'feed' },
    })!
    expect(memory.memoryId).toBe('pet:3')
    expect(memory.source).toBe('pet')
    expect(memory.detail).toEqual({ pet_id: 'pet_1' })
  })

  it('rejects malformed or unknown sources', () => {
    expect(normalizeMemory(null)).toBeNull()
    expect(normalizeMemory({ memory_id: 'x:1', source: 'hologram', title: 'Nope' })).toBeNull()
    expect(normalizeMemory({ memory_id: 'x:1', source: 'pet', title: '  ' })).toBeNull()
  })

  it('keeps an unparseable date as empty instead of rendering Invalid Date', () => {
    expect(normalizeMemory({ memory_id: 'pet:1', source: 'pet', title: 'Fed', at: 'soon' })!.at).toBe('')
  })

  it('deduplicates a list and drops invalid items', () => {
    const list = normalizeMemories([
      { memory_id: 'a:1', source: 'activity', title: 'One' },
      { memory_id: 'a:1', source: 'activity', title: 'One again' },
      { memory_id: 'a:2', source: 'capture', title: 'Two' },
      { memory_id: '', source: 'capture', title: 'Bad' },
    ])
    expect(list.map(item => item.memoryId)).toEqual(['a:1', 'a:2'])
  })
})

describe('favourites', () => {
  it('normalises a saved favourite and its snapshot', () => {
    const favourite = normalizeFavourite({
      memory_id: 'capture:cap-1',
      snapshot: { source: 'capture', title: 'Sunset', at: '2026-12-10T09:00:00Z', detail: { room_id: 'living' } },
      created_at: '2026-12-10T10:00:00Z',
    })!
    expect(favourite.memoryId).toBe('capture:cap-1')
    expect(favourite.snapshot.title).toBe('Sunset')
    expect(normalizeFavourite({ memory_id: 'x:1', snapshot: { source: 'nope', title: 'x' } })).toBeNull()
  })

  it('snapshots exactly the fields the server accepts', () => {
    expect(snapshotFor(entry())).toEqual({
      source: 'activity', title: 'Placed furniture', at: entry().at, detail: { furniture_type: 'sofa' },
    })
  })
})

describe('timeline helpers', () => {
  it('filters by active sources, treating an empty filter as all', () => {
    const entries = [entry(), entry({ memoryId: 'pet:1', source: 'pet', title: 'Fed' })]
    expect(filterMemories(entries, [])).toHaveLength(2)
    expect(filterMemories(entries, ['pet']).map(item => item.memoryId)).toEqual(['pet:1'])
  })

  it('groups entries by day preserving newest-first order', () => {
    const today = new Date(2026, 11, 10, 12, 0, 0).toISOString()
    const yesterday = new Date(2026, 11, 9, 12, 0, 0).toISOString()
    const entries = [
      entry({ memoryId: 'a:1', at: today }),
      entry({ memoryId: 'a:2', at: today }),
      entry({ memoryId: 'a:3', at: yesterday }),
      entry({ memoryId: 'a:4', at: '' }),
    ]
    const days = groupByDay(entries, NOW)
    expect(days.map(day => day.label)).toEqual(['Today', 'Yesterday', 'Undated'])
    expect(days[0].entries.map(item => item.memoryId)).toEqual(['a:1', 'a:2'])
  })

  it('labels days and formats times defensively', () => {
    expect(dayLabel(NOW, NOW)).toBe('Today')
    expect(dayLabel(new Date(2026, 11, 9), NOW)).toBe('Yesterday')
    expect(dayLabel(new Date(2026, 10, 1), NOW)).toContain('Nov')
    expect(dayLabel(null, NOW)).toBe('Undated')
    expect(formatMemoryTime('')).toBe('')
    expect(formatMemoryTime('not a date')).toBe('')
    expect(sourceLabel('achievement')).toBe('Achievements')
  })
})
