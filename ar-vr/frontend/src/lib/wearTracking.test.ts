import { describe, expect, it } from 'vitest'
import { loadWearLog, mergeWearLogs, normalizeWearLog, recordWear, saveWearLog, summariseWardrobe, wearCount, wearSyncDelta, type WearLog } from './wearTracking'

function memoryStorage(seed: Record<string, string> = {}) {
  const data = new Map(Object.entries(seed))
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => { data.set(key, value) },
  }
}

describe('wearTracking', () => {
  it('records wears immutably and counts them', () => {
    const empty: WearLog = {}
    const once = recordWear(empty, 'coat-1', '2026-12-13T10:00:00.000Z')
    const twice = recordWear(once, 'coat-1', '2026-12-14T10:00:00.000Z')
    expect(empty).toEqual({})
    expect(wearCount(twice, 'coat-1')).toBe(2)
    expect(twice['coat-1'].lastWornAt).toBe('2026-12-14T10:00:00.000Z')
    expect(wearCount(twice, 'missing')).toBe(0)
    expect(recordWear(twice, '', 'now')).toBe(twice)
  })

  it('round-trips through storage scoped per user', () => {
    const storage = memoryStorage()
    saveWearLog('user-a', recordWear({}, 'tee', '2026-12-13T09:00:00.000Z'), storage)
    expect(loadWearLog('user-a', storage)['tee'].count).toBe(1)
    expect(loadWearLog('user-b', storage)).toEqual({})
  })

  it('summarises wear and sustainability across the wardrobe', () => {
    const log: WearLog = { coat: { count: 2, lastWornAt: '2026-12-13T10:00:00Z' } }
    const insights = summariseWardrobe([
      { item_id: 'coat', name: 'Wool coat', wear_count: 3, sustainability_score: 80 },
      { item_id: 'tee', name: 'Tee', sustainability_score: 60 },
      { item_id: 'scarf' },
    ], log)
    expect(insights.total).toBe(3)
    expect(insights.worn).toBe(1)
    expect(insights.unworn).toBe(2)
    expect(insights.totalWears).toBe(5)
    expect(insights.averageSustainability).toBe(70)
    expect(insights.mostWorn).toEqual({ itemId: 'coat', label: 'Wool coat', count: 5 })
    expect(summariseWardrobe([], {}).averageSustainability).toBeNull()
    expect(summariseWardrobe([], {}).mostWorn).toBeNull()
  })

  it('merges server and local logs by max count without double-counting', () => {
    const server: WearLog = {
      coat: { count: 3, lastWornAt: '2026-12-14T10:00:00Z' },
      tee: { count: 1, lastWornAt: '2026-12-10T10:00:00Z' },
    }
    const local: WearLog = {
      coat: { count: 3, lastWornAt: '2026-12-14T10:00:00Z' },
      scarf: { count: 2, lastWornAt: '2026-12-15T10:00:00Z' },
    }
    const merged = mergeWearLogs(server, local)
    expect(merged.coat).toEqual({ count: 3, lastWornAt: '2026-12-14T10:00:00Z' })
    expect(merged.tee.count).toBe(1)
    expect(merged.scarf.count).toBe(2)
    // Only the not-yet-synced local wears are posted back.
    expect(wearSyncDelta(merged, server)).toEqual({
      scarf: { countDelta: 2, lastWornAt: '2026-12-15T10:00:00Z' },
    })
    expect(normalizeWearLog({ bad: { count: 'x' }, ok: { count: 4, lastWornAt: 't' } })).toEqual({
      ok: { count: 4, lastWornAt: 't' },
    })
  })

  it('ignores corrupt payloads and invalid records', () => {
    const corrupt = memoryStorage({ 'orvyne.wear.v1.u': '{nope' })
    expect(loadWearLog('u', corrupt)).toEqual({})
    const invalid = memoryStorage({
      'orvyne.wear.v1.u': JSON.stringify({ a: { count: -3 }, b: { count: 2, lastWornAt: 'x' }, c: 'junk' }),
    })
    expect(loadWearLog('u', invalid)).toEqual({ b: { count: 2, lastWornAt: 'x' } })
  })
})
