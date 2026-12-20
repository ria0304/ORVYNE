import { describe, expect, it, vi } from 'vitest'
import { DestinationRegistry } from './destinationRegistry'
import { WorldRuntime, type WorldServicePort } from './worldRuntime'

function registry(): DestinationRegistry {
  const r = new DestinationRegistry()
  r.registerAll([
    { id: 'personal-home', name: 'Home', category: 'personal', kind: 'home', blueprintId: 'personal-home', spawn: { x: 0, y: 0, z: 0 }, capabilities: ['batisse', 'wardrobe'], activityIds: [], presenceScope: 'private', streamRadius: 30 },
    { id: 'orvyne-museum', name: 'Museum', category: 'cultural', kind: 'interior', blueprintId: 'orvyne-museum', spawn: { x: 0, y: 1.6, z: 8 }, capabilities: ['luna'], activityIds: [], presenceScope: 'public', streamRadius: 60 },
  ])
  return r
}

function services(overrides: Partial<WorldServicePort> = {}): WorldServicePort {
  return {
    interact: vi.fn(async () => ({ state: { open: true }, message: 'Door opened', changed: true })),
    enterDestination: vi.fn(async () => undefined),
    exitDestination: vi.fn(async () => undefined),
    sendProgression: vi.fn(async () => undefined),
    ...overrides,
  }
}

describe('world runtime', () => {
  it('enters a destination and publishes a world event', async () => {
    const seen: string[] = []
    const runtime = new WorldRuntime({ registry: registry(), onEvent: event => seen.push(event.kind) })
    const destination = await runtime.enter('orvyne-museum')
    expect(destination.name).toBe('Museum')
    expect(runtime.state).toMatchObject({ status: 'active', destinationId: 'orvyne-museum' })
    expect(seen).toContain('destination.entered')
  })

  it('rejects an unknown destination and reports failure', async () => {
    const runtime = new WorldRuntime({ registry: registry() })
    await expect(runtime.enter('nowhere')).rejects.toThrow(/Unknown destination/)
    expect(runtime.state.status).toBe('failed')
  })

  it('switches destinations and persists on exit', async () => {
    const port = services()
    const runtime = new WorldRuntime({ registry: registry(), services: port })
    await runtime.enter('orvyne-museum')
    await runtime.enter('personal-home')
    expect(port.exitDestination).toHaveBeenCalledTimes(1)
    expect(port.enterDestination).toHaveBeenCalledTimes(2)
    expect(runtime.state.destinationId).toBe('personal-home')
    await runtime.exit()
    expect(runtime.state.status).toBe('idle')
  })

  it('routes interactions through the world service and records the result', async () => {
    const port = services()
    const seen: Array<{ kind: string; payload: Record<string, unknown> }> = []
    const runtime = new WorldRuntime({ registry: registry(), services: port, onEvent: event => seen.push({ kind: event.kind, payload: event.payload }) })
    await runtime.enter('personal-home')
    const result = await runtime.interact({ objectKey: 'home:kitchen:door', kind: 'door', action: 'open' })
    expect(result).toEqual({ state: { open: true }, message: 'Door opened', changed: true })
    expect(port.interact).toHaveBeenCalledWith({ objectKey: 'home:kitchen:door', kind: 'door', action: 'open' }, 'personal-home')
    expect(seen.map(entry => entry.kind)).toEqual(['destination.entered', 'object.interaction_requested', 'object.interacted'])
    expect(seen[2].payload).toMatchObject({ objectKey: 'home:kitchen:door', changed: true })
  })

  it('publishes a failure event and rethrows when the service fails', async () => {
    const port = services({ interact: vi.fn(async () => { throw new Error('offline') }) })
    const seen: string[] = []
    const runtime = new WorldRuntime({ registry: registry(), services: port, onEvent: event => seen.push(event.kind) })
    await runtime.enter('personal-home')
    await expect(runtime.interact({ objectKey: 'k', kind: 'door', action: 'open' })).rejects.toThrow('offline')
    expect(seen).toContain('object.interaction_failed')
  })

  it('answers honestly when no world service is connected', async () => {
    const runtime = new WorldRuntime({ registry: registry() })
    await runtime.enter('personal-home')
    const result = await runtime.interact({ objectKey: 'k', kind: 'door', action: 'open' })
    expect(result.changed).toBe(false)
    expect(result.message).toMatch(/No world service/)
  })

  it('bridges world events into activities and sends progression intents', async () => {
    const port = services()
    const runtime = new WorldRuntime({ registry: registry(), services: port })
    await runtime.enter('personal-home')
    runtime.dispatch({ kind: 'furniture.placed', destinationId: 'personal-home', payload: { furnitureId: 'chair' } })
    runtime.dispatch({ kind: 'garment.tried', destinationId: 'personal-home' })
    // Entering the home is itself an exploration activity, then furniture and fitting.
    expect(runtime.state.activities).toBe(3)
    expect(runtime.activityHistory().map(record => record.activityId)).toEqual(['destination-explored', 'furniture-placed', 'garment-tried'])
    expect(port.sendProgression).toHaveBeenCalledTimes(3)
  })

  it('exposes a stable state snapshot', async () => {
    const runtime = new WorldRuntime({ registry: registry() })
    const before = runtime.state
    await runtime.enter('orvyne-museum')
    runtime.dispatch({ kind: 'luna.chatted' })
    const after = runtime.state
    expect(before.destinationId).toBeNull()
    expect(after.destinationId).toBe('orvyne-museum')
    expect(after.lastEventId).not.toBeNull()
    expect(after.activities).toBe(2) // destination.entered + luna.chatted
  })

  it('records failed destination persistence and retries it', async () => {
    let fail = true
    const seen: string[] = []
    const port = services({
      enterDestination: vi.fn(async () => {
        if (fail) throw new Error('offline')
      }),
    })
    const runtime = new WorldRuntime({ registry: registry(), services: port, onEvent: event => seen.push(event.kind) })
    await runtime.enter('orvyne-museum')
    expect(runtime.state).toMatchObject({
      status: 'active',
      destinationId: 'orvyne-museum',
      serverConfirmedDestinationId: null,
      pendingSync: { action: 'enter', destinationId: 'orvyne-museum', status: 'failed', error: 'offline' },
    })
    expect(seen).toContain('destination.sync_failed')

    fail = false
    expect(await runtime.retryPendingSync()).toBe(true)
    expect(port.enterDestination).toHaveBeenCalledTimes(2)
    expect(runtime.state.pendingSync).toMatchObject({ action: 'enter', status: 'confirmed', error: null })
    expect(runtime.state.serverConfirmedDestinationId).toBe('orvyne-museum')
  })

  it('records failed destination exit and reconciles it without trapping the player', async () => {
    let fail = true
    const port = services({
      exitDestination: vi.fn(async () => {
        if (fail) throw new Error('offline')
      }),
    })
    const runtime = new WorldRuntime({ registry: registry(), services: port })
    await runtime.enter('orvyne-museum')
    await runtime.exit()
    expect(runtime.state).toMatchObject({
      status: 'idle',
      destinationId: null,
      serverConfirmedDestinationId: 'orvyne-museum',
      pendingSync: { action: 'exit', destinationId: 'orvyne-museum', status: 'failed', error: 'offline' },
    })

    fail = false
    expect(await runtime.retryPendingSync()).toBe(true)
    expect(port.exitDestination).toHaveBeenCalledTimes(2)
    expect(runtime.state.pendingSync).toMatchObject({ action: 'exit', status: 'confirmed', error: null })
    expect(runtime.state.serverConfirmedDestinationId).toBeNull()
  })
})
