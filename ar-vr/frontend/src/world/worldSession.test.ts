import { describe, expect, it } from 'vitest'
import { DESTINATIONS, findDestination } from '../lib/worldDestinations'
import { getVenueBlueprint, venueDestinationIds } from '../lib/venues3d'
import {
  KNOWN_DESTINATION_IDS,
  WorldSessionStore,
  captureCitySnapshot,
  restoreCitySnapshot,
  resumeDestination,
  resumeVenuePosition,
  type SessionStorage,
} from './worldSession'

function memoryStorage(seed: Record<string, string> = {}): SessionStorage & { data: Map<string, string> } {
  const data = new Map(Object.entries(seed))
  return {
    data,
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => { data.set(key, value) },
    removeItem: key => { data.delete(key) },
  }
}

function clock() {
  let value = 1000
  return () => (value += 10)
}

function player() {
  return { position: { x: 3, y: 0, z: -4 }, yaw: 1.25, pitch: -0.3 }
}

function cruiser() {
  return { vehicle_id: 'personal-cruiser', position: [5, 0, -6] as [number, number, number], yaw: 0.5, speed: 4, parked: false }
}

describe('world session registry', () => {
  it('covers the full destination catalogue with unique, resolvable ids', () => {
    expect(KNOWN_DESTINATION_IDS).toHaveLength(DESTINATIONS.length)
    expect(new Set(KNOWN_DESTINATION_IDS).size).toBe(DESTINATIONS.length)
    for (const id of KNOWN_DESTINATION_IDS) {
      const destination = findDestination(id)
      expect(destination?.id).toBe(id)
      expect(destination?.category).toBeTruthy()
    }
  })

  it('gives every city destination a physical interior blueprint', () => {
    const interiors = new Set(venueDestinationIds())
    for (const id of KNOWN_DESTINATION_IDS) {
      expect(interiors.has(id), `missing venue blueprint for ${id}`).toBe(true)
      expect(getVenueBlueprint(id)?.destinationId).toBe(id)
    }
  })
})

describe('world session snapshots', () => {
  it('captures a player and cruiser without aliasing the source', () => {
    const vehicle = cruiser()
    const snapshot = captureCitySnapshot(player(), vehicle, true)
    expect(snapshot.position).toEqual([3, 0, -4])
    expect(snapshot.yaw).toBe(1.25)
    expect(snapshot.pitch).toBe(-0.3)
    expect(snapshot.vehicle).toMatchObject({ vehicleId: 'personal-cruiser', riding: true, speed: 4 })
    vehicle.position[0] = 99
    expect(snapshot.vehicle?.position[0]).toBe(5)
  })

  it('clamps captured pitch and keeps pitch-less legacy snapshots valid', () => {
    expect(captureCitySnapshot({ ...player(), pitch: 99 }, null, false).pitch).toBeCloseTo(Math.PI / 2 - 0.05)
    const storage = memoryStorage({
      'orvyne:world-session': JSON.stringify({
        version: 1, mode: 'city', destination: null,
        city: { position: [0, 0, 0], yaw: 0, vehicle: null },
        home: null, avatar: null, companion: null, venue: null, updatedAt: 1,
      }),
    })
    const legacy = new WorldSessionStore({ now: clock(), storage })
    expect(legacy.state.city?.pitch).toBeUndefined()
  })

  it('captures a player on foot without a vehicle', () => {
    expect(captureCitySnapshot(player(), null, false).vehicle).toBeNull()
  })

  it('returns a defensive copy when restoring', () => {
    const source = captureCitySnapshot(player(), cruiser(), true)
    const restored = restoreCitySnapshot(source)
    restored!.position[0] = 42
    expect(source.position[0]).toBe(3)
  })
})

describe('world session lifecycle', () => {
  it('enters a destination from the streets and returns the saved city snapshot on exit', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    const city = captureCitySnapshot(player(), cruiser(), true)
    store.saveCity(city)
    expect(store.mode).toBe('city')
    expect(store.destinationId).toBeNull()

    const entry = store.enterDestination('orvyne-museum')
    expect(store.mode).toBe('destination')
    expect(store.destinationId).toBe('orvyne-museum')
    expect(entry).toMatchObject({ id: 'orvyne-museum', name: 'ORVYNE Museum', category: 'cultural' })
    expect(entry.enteredAt).toBeGreaterThan(0)

    const restored = store.exitDestination()
    expect(store.mode).toBe('city')
    expect(store.destinationId).toBeNull()
    expect(restored).toEqual(city)
  })

  it('treats a second enter as travel between destinations and keeps the city snapshot', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    store.saveCity(captureCitySnapshot(player(), null, false))
    store.enterDestination('orvyne-museum')
    store.travelDestination('food-markets')
    expect(store.destinationId).toBe('food-markets')
    expect(store.state.city?.position).toEqual([3, 0, -4])
    expect(store.exitDestination()?.position).toEqual([3, 0, -4])
  })

  it('rejects unknown destinations and travel without a session', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    expect(() => store.enterDestination('not-a-place')).toThrow(/Unknown destination/)
    expect(() => store.travelDestination('orvyne-museum')).toThrow(/requires an active destination/)
  })

  it('exiting when idle is a null no-op', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    expect(store.exitDestination()).toBeNull()
    expect(store.mode).toBe('city')
  })

  it('saves avatar and companion identity without dropping existing state', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    store.saveIdentity({ avatar: { type: 'human', primary: 1, secondary: 2 } })
    store.saveIdentity({ companion: { id: 'luna', following: true, battery: 80 } })
    expect(store.state.avatar).toEqual({ type: 'human', primary: 1, secondary: 2 })
    expect(store.state.companion).toEqual({ id: 'luna', following: true, battery: 80 })
  })

  it('notifies subscribers in order and isolates a throwing listener', () => {
    const store = new WorldSessionStore({ now: clock(), storage: null })
    const seen: string[] = []
    store.subscribe(() => { throw new Error('boom') })
    store.subscribe(event => seen.push(event.type))
    store.saveCity(captureCitySnapshot(player(), null, false))
    store.enterDestination('orvyne-museum')
    store.exitDestination()
    expect(seen).toEqual(['city-saved', 'destination-entered', 'destination-exited'])
  })
})

describe('world session persistence', () => {
  it('round-trips through storage across store instances', () => {
    const storage = memoryStorage()
    const first = new WorldSessionStore({ now: clock(), storage })
    first.saveCity(captureCitySnapshot(player(), cruiser(), true))
    first.saveIdentity({ avatar: { type: 'human', primary: 1, secondary: 2 } })
    first.enterDestination('orvyne-beach')

    const second = new WorldSessionStore({ now: clock(), storage })
    expect(second.restore()).toBe(true)
    expect(second.destinationId).toBe('orvyne-beach')
    expect(second.state.city?.vehicle?.vehicleId).toBe('personal-cruiser')
    expect(second.state.avatar?.primary).toBe(1)
  })

  it('ignores corrupt payloads and unsupported versions', () => {
    const corrupt = memoryStorage({ 'orvyne:world-session': '{not json' })
    expect(new WorldSessionStore({ storage: corrupt }).restore()).toBe(false)

    const future = memoryStorage({ 'orvyne:world-session': JSON.stringify({ version: 999, mode: 'destination' }) })
    expect(new WorldSessionStore({ storage: future }).restore()).toBe(false)
  })

  it('drops an unknown persisted destination back to the streets', () => {
    const storage = memoryStorage({
      'orvyne:world-session': JSON.stringify({
        version: 1,
        mode: 'destination',
        destination: { id: 'gone', category: 'cultural', indoor: true, enteredAt: 5 },
        city: { position: [1, 0, 2], yaw: 0, vehicle: null },
        home: null,
        avatar: null,
        companion: null,
        updatedAt: 5,
      }),
    })
    const store = new WorldSessionStore({ storage })
    expect(store.restore()).toBe(true)
    expect(store.mode).toBe('city')
    expect(store.destinationId).toBeNull()
  })

  it('reset clears the persisted snapshot', () => {
    const storage = memoryStorage()
    const store = new WorldSessionStore({ storage, now: clock() })
    store.saveCity(captureCitySnapshot(player(), null, false))
    store.reset()
    expect(storage.data.has('orvyne:world-session')).toBe(false)
    expect(store.state.city).toBeNull()
  })
})

describe('world session resume', () => {
  it('resumes the destination the player was inside after a reload', () => {
    const storage = memoryStorage()
    const first = new WorldSessionStore({ storage, now: clock() })
    first.saveCity(captureCitySnapshot(player(), cruiser(), true))
    first.enterDestination('orvyne-beach')

    const reloaded = new WorldSessionStore({ storage, now: clock() })
    expect(reloaded.restore()).toBe(true)
    expect(resumeDestination(reloaded.state)).toBe('orvyne-beach')
    expect(reloaded.state.city?.vehicle?.riding).toBe(true)
  })

  it('does not resume an interior after the player returned to the streets', () => {
    const storage = memoryStorage()
    const store = new WorldSessionStore({ storage, now: clock() })
    store.enterDestination('orvyne-museum')
    store.exitDestination()
    expect(resumeDestination(store.state)).toBeNull()
  })

  it('resumes a city session at home/streets rather than an interior', () => {
    const store = new WorldSessionStore({ storage: null, now: clock() })
    store.saveCity(captureCitySnapshot(player(), null, false))
    expect(resumeDestination(store.state)).toBeNull()
  })

  it('resumes the exact spot inside the venue after a reload', () => {
    const storage = memoryStorage()
    const first = new WorldSessionStore({ storage, now: clock() })
    first.enterDestination('orvyne-museum')
    first.saveVenuePosition({ destinationId: 'orvyne-museum', position: [2.5, 0, -3.25], yaw: 0.75 })

    const reloaded = new WorldSessionStore({ storage, now: clock() })
    expect(reloaded.restore()).toBe(true)
    expect(resumeVenuePosition(reloaded.state, 'orvyne-museum')).toEqual({
      destinationId: 'orvyne-museum', position: [2.5, 0, -3.25], yaw: 0.75,
    })
    // A spot saved for another venue is never applied to this one.
    expect(resumeVenuePosition(reloaded.state, 'orvyne-beach')).toBeNull()
  })

  it('clears the venue spot on exit and on travel', () => {
    const store = new WorldSessionStore({ storage: null, now: clock() })
    store.enterDestination('orvyne-museum')
    store.saveVenuePosition({ destinationId: 'orvyne-museum', position: [1, 0, 1], yaw: 0 })
    store.travelDestination('orvyne-beach')
    expect(store.state.venue).toBeNull()
    store.saveVenuePosition({ destinationId: 'orvyne-beach', position: [1, 0, 1], yaw: 0 })
    store.exitDestination()
    expect(store.state.venue).toBeNull()
  })

  it('drops a persisted venue spot for an unknown destination or venue', () => {
    const storage = memoryStorage({
      'orvyne:world-session': JSON.stringify({
        version: 1,
        mode: 'destination',
        destination: { id: 'orvyne-museum', category: 'cultural', indoor: true, enteredAt: 5 },
        city: null,
        home: null,
        avatar: null,
        companion: null,
        venue: { destinationId: 'gone', position: [1, 0, 2], yaw: 0 },
        updatedAt: 5,
      }),
    })
    const store = new WorldSessionStore({ storage })
    expect(store.restore()).toBe(true)
    expect(store.state.venue).toBeNull()
  })
})
