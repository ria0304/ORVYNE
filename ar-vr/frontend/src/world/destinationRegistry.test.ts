import { describe, expect, it } from 'vitest'
import { DestinationError, DestinationRegistry, normalizeDestination, type DestinationDescriptor } from './destinationRegistry'

const base = (overrides: Partial<DestinationDescriptor> = {}): DestinationDescriptor => ({
  id: 'orvyne-museum',
  name: 'ORVYNE Museum',
  category: 'cultural',
  kind: 'interior',
  blueprintId: 'orvyne-museum',
  spawn: { x: 0, y: 1.6, z: 8 },
  capabilities: ['luna'],
  activityIds: ['destination-explored'],
  presenceScope: 'public',
  streamRadius: 60,
  ...overrides,
})

describe('destination registry', () => {
  it('normalises and registers a valid destination', () => {
    const registry = new DestinationRegistry()
    const destination = registry.register(base({ capabilities: ['luna', 'luna', 'wardrobe'] }))
    expect(destination.capabilities).toEqual(['luna', 'wardrobe'])
    expect(registry.size).toBe(1)
    expect(registry.get('orvyne-museum')?.name).toBe('ORVYNE Museum')
    expect(registry.require('orvyne-museum')).toBe(destination)
  })

  it('rejects duplicates and malformed descriptors', () => {
    const registry = new DestinationRegistry()
    registry.register(base())
    expect(() => registry.register(base())).toThrow(DestinationError)
    expect(() => registry.register(base({ id: 'Bad Id!' }))).toThrow(/Invalid destination id/)
    expect(() => registry.register(base({ id: 'no-radius', streamRadius: 0 }))).toThrow(/stream radius/)
    expect(() => registry.register(base({ id: 'no-spawn', spawn: { x: 0, y: Number.NaN, z: 0 } }))).toThrow(/spawn/)
    expect(() => registry.register(base({ id: 'no-name', name: ' ' }))).toThrow(/name/)
  })

  it('registerAll is all-or-nothing', () => {
    const registry = new DestinationRegistry()
    registry.register(base())
    expect(() => registry.registerAll([base({ id: 'gallery' }), base()])).toThrow(/already registered/)
    expect(registry.has('gallery')).toBe(false)
    expect(registry.size).toBe(1)
  })

  it('queries by category and capability', () => {
    const registry = new DestinationRegistry()
    registry.registerAll([
      base(),
      base({ id: 'jewellery-district', category: 'commercial', capabilities: ['velaris', 'luna'] }),
      base({ id: 'personal-home', category: 'personal', kind: 'home', capabilities: ['batisse', 'wardrobe'] }),
    ])
    expect(registry.byCategory('cultural').map(d => d.id)).toEqual(['orvyne-museum'])
    expect(registry.withCapability('luna').map(d => d.id).sort()).toEqual(['jewellery-district', 'orvyne-museum'])
    expect(registry.withCapability('batisse').map(d => d.id)).toEqual(['personal-home'])
    expect(registry.list()).toHaveLength(3)
  })

  it('defaults unknown presence scope to public and missing blueprint to the id', () => {
    const destination = normalizeDestination(base({ presenceScope: 'weird' as never, blueprintId: '' }))
    expect(destination.presenceScope).toBe('public')
    expect(destination.blueprintId).toBe('orvyne-museum')
  })

  it('require throws for an unknown id', () => {
    expect(() => new DestinationRegistry().require('missing')).toThrow(/Unknown destination/)
  })
})
