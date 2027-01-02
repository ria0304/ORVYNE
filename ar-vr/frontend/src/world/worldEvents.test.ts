import { describe, expect, it, vi } from 'vitest'
import { WorldEventBus } from './worldEvents'

describe('world event bus', () => {
  it('emits a typed envelope with defaults and an injected clock', () => {
    let now = 1000
    const bus = new WorldEventBus({ now: () => now })
    const event = bus.emit({ kind: 'destination.entered', destinationId: 'orvyne-museum' })
    expect(event.kind).toBe('destination.entered')
    expect(event.source).toBe('world')
    expect(event.destinationId).toBe('orvyne-museum')
    expect(event.actorId).toBeNull()
    expect(event.timestamp).toBe(1000)
    expect(event.payload).toEqual({})
    expect(event.id).toMatch(/^we_/)
    expect(bus.last).toBe(event.id)
    now = 2000
    expect(bus.emit({ kind: 'tick' }).timestamp).toBe(2000)
  })

  it('delivers to all subscribers and to kind subscribers', () => {
    const bus = new WorldEventBus()
    const all = vi.fn()
    const doors = vi.fn()
    const benches = vi.fn()
    bus.subscribe(all)
    bus.subscribeKind('object.interacted', doors)
    bus.subscribeKind('bench.sat', benches)
    bus.emit({ kind: 'object.interacted' })
    bus.emit({ kind: 'bench.sat' })
    expect(all).toHaveBeenCalledTimes(2)
    expect(doors).toHaveBeenCalledTimes(1)
    expect(benches).toHaveBeenCalledTimes(1)
  })

  it('unsubscribes cleanly', () => {
    const bus = new WorldEventBus()
    const listener = vi.fn()
    const off = bus.subscribe(listener)
    bus.emit({ kind: 'a' })
    off()
    bus.emit({ kind: 'b' })
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('isolates a failing listener and reports it without stopping others', () => {
    const errors: unknown[] = []
    const bus = new WorldEventBus({ onError: error => errors.push(error) })
    const healthy = vi.fn()
    bus.subscribe(() => { throw new Error('boom') })
    bus.subscribe(healthy)
    expect(() => bus.emit({ kind: 'x' })).not.toThrow()
    expect(healthy).toHaveBeenCalledTimes(1)
    expect(errors).toHaveLength(1)
  })

  it('gives every event a unique id', () => {
    const bus = new WorldEventBus()
    const ids = new Set(Array.from({ length: 50 }, () => bus.emit({ kind: 'k' }).id))
    expect(ids.size).toBe(50)
  })

  it('delivers a replayed idempotency key only once', () => {
    const bus = new WorldEventBus()
    const listener = vi.fn()
    bus.subscribe(listener)
    const first = bus.emit({ kind: 'object.interacted', idempotencyKey: 'k-1' })
    const replay = bus.emit({ kind: 'object.interacted', idempotencyKey: 'k-1' })
    expect(listener).toHaveBeenCalledTimes(1)
    expect(first.idempotencyKey).toBe('k-1')
    expect(replay.idempotencyKey).toBe('k-1')
    expect(bus.last).toBe(first.id)
    bus.emit({ kind: 'object.interacted', idempotencyKey: 'k-2' })
    expect(listener).toHaveBeenCalledTimes(2)
  })
})
