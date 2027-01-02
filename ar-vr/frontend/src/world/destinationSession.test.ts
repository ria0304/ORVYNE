import { describe, expect, it, vi } from 'vitest'
import { DestinationSession, DestinationSessionError, type DestinationSessionPorts } from './destinationSession'
import type { DestinationDescriptor } from './destinationRegistry'

const museum: DestinationDescriptor = {
  id: 'orvyne-museum', name: 'Museum', category: 'cultural', kind: 'interior',
  blueprintId: 'orvyne-museum', spawn: { x: 0, y: 1.6, z: 8 }, capabilities: [], activityIds: [],
  presenceScope: 'public', streamRadius: 40,
}
const gallery: DestinationDescriptor = { ...museum, id: 'art-galleries', name: 'Galleries' }

function ports(overrides: Partial<DestinationSessionPorts> = {}): DestinationSessionPorts & { phases: string[] } {
  const phases: string[] = []
  const base: DestinationSessionPorts = {
    load: vi.fn(),
    initialize: vi.fn(),
    enter: vi.fn(),
    persist: vi.fn(),
    unload: vi.fn(),
    onPhase: snapshot => { phases.push(snapshot.phase) },
  }
  return Object.assign({ ...base, ...overrides, phases }, { phases })
}

describe('destination session lifecycle', () => {
  it('runs the full lifecycle in order and persists on exit', async () => {
    const p = ports()
    const session = new DestinationSession(p)
    await session.enter(museum)
    expect(p.phases).toEqual(['loading', 'initializing', 'active'])
    expect(session.state).toEqual({ phase: 'active', destinationId: 'orvyne-museum', error: null })
    await session.exit()
    expect(p.persist).toHaveBeenCalledTimes(1)
    expect(p.unload).toHaveBeenCalledTimes(1)
    expect(p.phases).toEqual(['loading', 'initializing', 'active', 'persisting', 'unloading', 'idle'])
    expect(session.state).toEqual({ phase: 'idle', destinationId: null, error: null })
  })

  it('entering the same destination again is a no-op', async () => {
    const p = ports()
    const session = new DestinationSession(p)
    await session.enter(museum)
    await session.enter(museum)
    expect(p.load).toHaveBeenCalledTimes(1)
  })

  it('entering another destination exits the first cleanly', async () => {
    const p = ports()
    const session = new DestinationSession(p)
    await session.enter(museum)
    await session.enter(gallery)
    expect(p.persist).toHaveBeenCalledTimes(1)
    expect(p.unload).toHaveBeenCalledTimes(1)
    expect(session.state.destinationId).toBe('art-galleries')
  })

  it('exiting when idle is a no-op', async () => {
    const p = ports()
    const session = new DestinationSession(p)
    await session.exit()
    expect(p.unload).not.toHaveBeenCalled()
  })

  it('a failed load disposes and reports, leaving the session idle', async () => {
    const p = ports({ load: () => { throw new Error('geometry missing') } })
    const session = new DestinationSession(p)
    await expect(session.enter(museum)).rejects.toBeInstanceOf(DestinationSessionError)
    expect(p.unload).toHaveBeenCalledTimes(1)
    expect(session.state).toEqual({ phase: 'idle', destinationId: null, error: 'geometry missing' })
  })

  it('serialises concurrent transitions', async () => {
    const order: string[] = []
    const p = ports({
      load: async (d) => { await Promise.resolve(); order.push(`load:${d.id}`) },
      unload: (d) => { order.push(`unload:${d.id}`) },
    })
    const session = new DestinationSession(p)
    await Promise.all([session.enter(museum), session.enter(gallery)])
    expect(order).toEqual(['load:orvyne-museum', 'unload:orvyne-museum', 'load:art-galleries'])
    expect(session.state.destinationId).toBe('art-galleries')
  })

  it('a failed persist does not trap the user in the destination', async () => {
    const p = ports({ persist: () => { throw new Error('offline') } })
    const session = new DestinationSession(p)
    await session.enter(museum)
    await session.exit()
    expect(session.state.phase).toBe('idle')
  })

  it('an observer that throws never breaks the session', async () => {
    const p = ports({ onPhase: () => { throw new Error('observer') } })
    const session = new DestinationSession(p)
    await session.enter(museum)
    expect(session.state.phase).toBe('active')
  })
})
