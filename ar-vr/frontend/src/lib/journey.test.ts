import { describe, expect, it } from 'vitest'
import { applyJourneyEvent, emptyJourney, journeyProgress, loadJourney, mergeServerJourney, saveJourney, stageForEvent } from './journey'

const memory = () => {
  const data = new Map<string, string>()
  return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) }
}

describe('journey', () => {
  it('maps real world events to stages', () => {
    expect(stageForEvent({ type: 'station-opened', station: 'wardrobe' })).toBe('style')
    expect(stageForEvent({ type: 'station-opened', station: 'fitting-room' })).toBe('style')
    expect(stageForEvent({ type: 'station-opened', station: 'display case' })).toBe('discover')
    expect(stageForEvent({ type: 'station-opened', station: 'decorative workshop' })).toBeNull()
    expect(stageForEvent({ type: 'mall-entered' })).toBe('shop')
    expect(stageForEvent({ type: 'venue-visited', venueId: 'mall-velaris' })).toBe('discover')
    expect(stageForEvent({ type: 'venue-visited', venueId: 'mall-tryon' })).toBeNull()
    expect(stageForEvent({ type: 'cruiser-ridden' })).toBe('drive')
    expect(stageForEvent({ type: 'npc-talked' })).toBe('belong')
  })
  it('is idempotent and returns the same object when nothing changes', () => {
    const once = applyJourneyEvent(emptyJourney(), { type: 'mall-entered' })
    expect(once.shop).toBe(true)
    expect(applyJourneyEvent(once, { type: 'mall-entered' })).toBe(once)
    expect(applyJourneyEvent(once, { type: 'venue-visited', venueId: 'mall-tryon' })).toBe(once)
  })
  it('reports progress and the next stage', () => {
    let s = emptyJourney()
    expect(journeyProgress(s)).toEqual({ done: 0, total: 6, next: expect.objectContaining({ id: 'home' }) })
    s = applyJourneyEvent(applyJourneyEvent(s, { type: 'home-walked' }), { type: 'cruiser-ridden' })
    const p = journeyProgress(s)
    expect(p.done).toBe(2)
    expect(p.next?.id).toBe('style')
  })
  it('merges server-authoritative stages without un-earning local ones', () => {
    const local = applyJourneyEvent(emptyJourney(), { type: 'home-walked' })
    const merged = mergeServerJourney(local, {
      stages: [
        { id: 'home', completed: false },
        { id: 'shop', completed: true },
        { id: 'drive', completed: true },
        { id: 'bogus', completed: true },
        'junk',
      ],
    })
    expect(merged).toEqual({ ...emptyJourney(), home: true, shop: true, drive: true })
    // Nothing new from the server: same object back (no spurious renders).
    expect(mergeServerJourney(local, { stages: [{ id: 'home', completed: true }] })).toBe(local)
    expect(mergeServerJourney(local, null)).toBe(local)
    expect(mergeServerJourney(local, {})).toBe(local)
  })

  it('persists per user and ignores corrupt data', () => {
    const store = memory()
    saveJourney('a', applyJourneyEvent(emptyJourney(), { type: 'npc-talked' }), store)
    expect(loadJourney('a', store).belong).toBe(true)
    expect(loadJourney('b', store).belong).toBe(false)
    store.setItem('orvyne.journey.v1.c', '{nope')
    expect(loadJourney('c', store)).toEqual(emptyJourney())
    store.setItem('orvyne.journey.v1.d', JSON.stringify({ home: 'yes', shop: true }))
    expect(loadJourney('d', store)).toEqual({ ...emptyJourney(), shop: true })
  })
})
