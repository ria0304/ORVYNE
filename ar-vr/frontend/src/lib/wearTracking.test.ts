import { describe, expect, it } from 'vitest'
import { loadWearLog, recordWear, saveWearLog, summariseWardrobe, wearCount, type WearLog } from './wearTracking'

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

  it('ignores corrupt payloads and invalid records', () => {
    const corrupt = memoryStorage({ 'orvyne.wear.v1.u': '{nope' })
    expect(loadWearLog('u', corrupt)).toEqual({})
    const invalid = memoryStorage({
      'orvyne.wear.v1.u': JSON.stringify({ a: { count: -3 }, b: { count: 2, lastWornAt: 'x' }, c: 'junk' }),
    })
    expect(loadWearLog('u', invalid)).toEqual({ b: { count: 2, lastWornAt: 'x' } })
  })
})
