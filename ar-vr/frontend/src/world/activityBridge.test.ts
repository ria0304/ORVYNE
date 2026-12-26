import { describe, expect, it, vi } from 'vitest'
import { ActivityBridge, summaryByCategory, type ActivityDefinition } from './activityBridge'
import { WorldEventBus } from './worldEvents'

describe('activity bridge', () => {
  it('maps world events to activities and progression intents', () => {
    const activities = vi.fn()
    const progression = vi.fn()
    const bridge = new ActivityBridge(ActivityBridge.defaultDefinitions(), { onActivity: activities, onProgression: progression })
    const bus = new WorldEventBus()
    const event = bus.emit({ kind: 'furniture.placed', destinationId: 'personal-home', payload: { furnitureId: 'chair' } })
    const records = bridge.handle(event)
    expect(records).toHaveLength(1)
    expect(records[0]).toMatchObject({ activityId: 'furniture-placed', category: 'construction' })
    expect(activities).toHaveBeenCalledTimes(1)
    expect(progression).toHaveBeenCalledWith(expect.objectContaining({
      eventKind: 'furniture_placed',
      dedupeKey: `furniture_placed:${event.id}`,
      activityId: 'furniture-placed',
    }))
  })

  it('emits nothing for unrelated events', () => {
    const bridge = new ActivityBridge()
    expect(bridge.handle(new WorldEventBus().emit({ kind: 'weather.changed' }))).toEqual([])
  })

  it('never emits the same progression intent twice for one event', () => {
    const progression = vi.fn()
    const bridge = new ActivityBridge(ActivityBridge.defaultDefinitions(), { onProgression: progression })
    const event = new WorldEventBus().emit({ kind: 'outfit.saved' })
    bridge.handle(event)
    bridge.handle(event)
    expect(progression).toHaveBeenCalledTimes(1)
  })

  it('dedupes progression by idempotency key across replayed event ids', () => {
    const progression = vi.fn()
    const bridge = new ActivityBridge(ActivityBridge.defaultDefinitions(), { onProgression: progression })
    const event = new WorldEventBus().emit({ kind: 'outfit.saved', idempotencyKey: 'look-1' })
    bridge.handle(event)
    bridge.handle({ ...event, id: 'we_replayed' })
    expect(progression).toHaveBeenCalledTimes(1)
    expect(progression).toHaveBeenCalledWith(expect.objectContaining({ dedupeKey: 'look_saved:look-1' }))
  })

  it('honours destination-kind restrictions', () => {
    const definitions: ActivityDefinition[] = [
      { id: 'indoor-only', label: 'Indoor', category: 'exploration', trigger: 'destination.entered', destinationKinds: ['interior'], progressionEvent: 'room_discovered', xp: 1 },
    ]
    const bridge = new ActivityBridge(definitions)
    const bus = new WorldEventBus()
    expect(bridge.handle(bus.emit({ kind: 'destination.entered', payload: { destinationKind: 'interior' } }))).toHaveLength(1)
    expect(bridge.handle(bus.emit({ kind: 'destination.entered', payload: { destinationKind: 'exterior' } }))).toHaveLength(0)
  })

  it('covers the nine activity categories through default definitions', () => {
    const categories = new Set(ActivityBridge.defaultDefinitions().map(definition => definition.category))
    expect(categories).toEqual(new Set(['construction', 'wardrobe', 'fitting', 'exploration', 'creation', 'social', 'narrative', 'world-building', 'leisure']))
  })

  it('summarises history by category', () => {
    const bridge = new ActivityBridge()
    const bus = new WorldEventBus()
    bridge.handle(bus.emit({ kind: 'furniture.placed' }))
    bridge.handle(bus.emit({ kind: 'garment.tried' }))
    bridge.handle(bus.emit({ kind: 'presence.activity_completed' }))
    const summary = summaryByCategory(bridge.history())
    expect(summary.construction).toBe(1)
    expect(summary.fitting).toBe(1)
    expect(summary.social).toBe(1)
    expect(summary.exploration).toBe(0)
    expect(bridge.history()).toHaveLength(3)
  })
})
