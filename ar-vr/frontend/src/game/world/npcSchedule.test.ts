import { describe, expect, it } from 'vitest'
import {
  bondLineAt, isWeekendDay, LANE_NPCS, LANE_PLACES, lineAt, nextChangeHour, npcById, placeAt,
  scheduleIsComplete, segmentAt, waypointFor,
} from './npcSchedule'

describe('npcSchedule', () => {
  it('every neighbour has a complete 0..24 schedule pointing at real places', () => {
    expect(LANE_NPCS.length).toBeGreaterThanOrEqual(10)
    const ids = new Set<string>()
    for (const npc of LANE_NPCS) {
      expect(ids.has(npc.id)).toBe(false)
      ids.add(npc.id)
      expect(scheduleIsComplete(npc), npc.id).toBe(true)
    }
  })

  it('Pack 2: every neighbour has a valid rig form and a dressed outfit', () => {
    const kinds = new Set(['top', 'outer', 'dress', 'bottom', 'skirt', 'shoes', 'bag', 'accessory'])
    const types = new Set<string>()
    for (const npc of LANE_NPCS) {
      expect(['human', 'elf', 'cat', 'dog']).toContain(npc.avatarType)
      types.add(npc.avatarType)
      expect(npc.outfit.length, npc.id).toBeGreaterThanOrEqual(3)
      for (const item of npc.outfit) {
        expect(kinds.has(item.kind), `${npc.id}:${item.kind}`).toBe(true)
        expect(item.color).toMatch(/^#[0-9a-f]{6}$/i)
        expect(item.name.length).toBeGreaterThan(0)
      }
    }
    // Variety, not five identical figures.
    expect(types.size).toBeGreaterThanOrEqual(3)
  })

  it('gives every neighbour a place at every hour of the day', () => {
    for (const npc of LANE_NPCS) {
      for (let hour = 0; hour < 24; hour++) {
        const place = placeAt(npc, hour + 0.5)
        expect(place, `${npc.id} @ ${hour}`).toBeDefined()
        expect(Object.values(LANE_PLACES)).toContain(place)
      }
    }
  })

  it('keeps Ines at Studio 12 during studio hours and home at night', () => {
    const ines = npcById('ines')!
    expect(placeAt(ines, 10)).toBe(LANE_PLACES.studio)
    expect(placeAt(ines, 17.9)).toBe(LANE_PLACES.studio)
    expect(placeAt(ines, 19)).toBe(LANE_PLACES.cafe)
    expect(placeAt(ines, 3)).toBe(LANE_PLACES.eastHome)
  })

  it('puts Mara at the café counter in the morning, out on errands later', () => {
    const mara = npcById('mara')!
    expect(placeAt(mara, 8)).toBe(LANE_PLACES.cafe)
    expect(segmentAt(mara, 16).activity).toContain('errands')
    expect(placeAt(mara, 23)).toBe(LANE_PLACES.westHome)
  })

  it('the venue cast also walks the Lane on full schedules', () => {
    for (const id of ['lumi', 'orin', 'mia', 'sora', 'noor', 'juno']) {
      const npc = npcById(id)!
      expect(npc, id).toBeDefined()
      expect(scheduleIsComplete(npc), id).toBe(true)
      if (npc.weekend) expect(scheduleIsComplete({ ...npc, schedule: npc.weekend }), `${id} weekend`).toBe(true)
    }
    expect(placeAt(npcById('lumi')!, 8)).toBe(LANE_PLACES.market)
    expect(placeAt(npcById('orin')!, 10)).toBe(LANE_PLACES.cafeTables)
    expect(placeAt(npcById('mia')!, 11)).toBe(LANE_PLACES.studio)
    expect(placeAt(npcById('sora')!, 11)).toBe(LANE_PLACES.boutique)
    expect(placeAt(npcById('noor')!, 14)).toBe(LANE_PLACES.cafe)
    expect(placeAt(npcById('juno')!, 9)).toBe(LANE_PLACES.boutique)
  })

  it('Jun runs at dawn and jogs at dusk', () => {
    const jun = npcById('jun')!
    expect(segmentAt(jun, 7).place).toBe('laneNorth')
    expect(segmentAt(jun, 19).place).toBe('laneSouth')
  })

  it('segment boundaries belong to the segment that starts there', () => {
    const ines = npcById('ines')!
    expect(segmentAt(ines, 9).place).toBe('studio')
    expect(segmentAt(ines, 8.999).place).toBe('eastHome')
    expect(nextChangeHour(ines, 10)).toBe(18)
    expect(nextChangeHour(ines, 22)).toBe(0)
  })

  it('wraps hours beyond a day instead of falling off the ends', () => {
    const ines = npcById('ines')!
    expect(placeAt(ines, 24 + 10)).toBe(placeAt(ines, 10))
    expect(placeAt(ines, -2)).toBe(placeAt(ines, 22))
    expect(placeAt(ines, Number.NaN)).toBe(placeAt(ines, 0))
  })

  it('Priority 5: shopkeepers, shoppers and the night watch keep their rounds', () => {
    const petra = npcById('petra')!
    expect(placeAt(petra, 10)).toBe(LANE_PLACES.boutique)
    const omar = npcById('omar')!
    expect(placeAt(omar, 9)).toBe(LANE_PLACES.market)
    const otto = npcById('otto')!
    expect(placeAt(otto, 2)).toBe(LANE_PLACES.laneNorth)
    expect(placeAt(otto, 12)).toBe(LANE_PLACES.eastHome)
    const bea = npcById('bea')!
    expect(placeAt(bea, 13)).toBe(LANE_PLACES.boutique)
    const rhea = npcById('rhea')!
    expect(placeAt(rhea, 13)).toBe(LANE_PLACES.studio)
  })

  it('Priority 5: weekend routines replace weekday ones on days 5-6 of the cycle', () => {
    expect(isWeekendDay(5)).toBe(true)
    expect(isWeekendDay(6)).toBe(true)
    expect(isWeekendDay(7)).toBe(false)
    expect(isWeekendDay(2)).toBe(false)
    const omar = npcById('omar')!
    // Weekday 15:00 is mid-Lane deliveries; Saturday (day 5) 15:00 is market day.
    expect(placeAt(omar, 15)).toBe(LANE_PLACES.laneMid)
    expect(placeAt(omar, 15, 5)).toBe(LANE_PLACES.market)
    expect(placeAt(omar, 15, 12)).toBe(LANE_PLACES.market)
    // Neighbours without a weekend table keep their weekday routine.
    const ines = npcById('ines')!
    expect(placeAt(ines, 10, 5)).toBe(placeAt(ines, 10))
  })

  it('Priority 5: pedestrians route through doors, never shopfront walls', () => {
    // From the street to the boutique: head for the door first.
    expect(waypointFor(LANE_PLACES.boutique, { x: 4.6, z: -6 })).toEqual(LANE_PLACES.boutique.door)
    // Already inside: go straight to the place.
    expect(waypointFor(LANE_PLACES.boutique, { x: -9.5, z: -1 })).toBe(LANE_PLACES.boutique)
    // Café from mid-Lane: via the café door.
    expect(waypointFor(LANE_PLACES.cafeTables, { x: -4.6, z: -6 })).toEqual(LANE_PLACES.cafeTables.door)
    // Leaving the boutique for the street: exit via the door.
    expect(waypointFor(LANE_PLACES.laneMid, { x: -10, z: -2 })).toEqual(LANE_PLACES.boutique.door)
    // Street to street: direct.
    expect(waypointFor(LANE_PLACES.laneMid, { x: -4, z: -10 })).toBe(LANE_PLACES.laneMid)
  })

  it('Priority 5: relationship notes exist for the Lane web and resolve by id', () => {
    const ines = npcById('ines')!
    expect(bondLineAt(ines, 'mara')).toContain('Mara')
    expect(bondLineAt(ines, 'petra')).toContain('Petra')
    expect(bondLineAt(ines, 'nobody')).toBeNull()
    const petra = npcById('petra')!
    expect(bondLineAt(petra, 'bea')).toContain('Bea')
  })

  it('always has a neighbour line, banded by hour', () => {
    for (const npc of LANE_NPCS) {
      for (let hour = 0; hour < 24; hour++) {
        expect(lineAt(npc, hour + 0.25).length).toBeGreaterThan(0)
      }
      expect(lineAt(npc, 8)).toBe(npc.lines.morning)
      expect(lineAt(npc, 13)).toBe(npc.lines.day)
      expect(lineAt(npc, 19)).toBe(npc.lines.evening)
      expect(lineAt(npc, 2)).toBe(npc.lines.night)
    }
  })
})
