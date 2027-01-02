/**
 * ORVYNE destination registry.
 *
 * A destination is a place in the world described by data, not by bespoke
 * code: identity, category, how it is loaded, where the player spawns, which
 * world capabilities it exposes, and which activities can happen there.
 *
 * The registry validates every descriptor so a malformed destination fails at
 * registration time instead of halfway through loading.
 */

export type DestinationCategory = 'residential' | 'commercial' | 'recreational' | 'cultural' | 'personal'
export type DestinationKind = 'interior' | 'exterior' | 'home'
export type PresenceScopeKind = 'public' | 'personal' | 'private'

export interface SpawnPoint { x: number; y: number; z: number }

export interface DestinationDescriptor {
  id: string
  name: string
  category: DestinationCategory
  kind: DestinationKind
  /** Identifier of the scene component / blueprint that builds this place. */
  blueprintId: string
  spawn: SpawnPoint
  /** World capabilities reachable here (wardrobe, tryon, velaris, luna, batisse...). */
  capabilities: string[]
  /** Activity ids from the activity bridge that can happen here. */
  activityIds: string[]
  presenceScope: PresenceScopeKind
  /** Metres within which scene entities stay streamed in. */
  streamRadius: number
}

export const DESTINATION_CATEGORIES: readonly DestinationCategory[] = ['residential', 'commercial', 'recreational', 'cultural', 'personal']
export const DESTINATION_KINDS: readonly DestinationKind[] = ['interior', 'exterior', 'home']
export const PRESENCE_SCOPE_KINDS: readonly PresenceScopeKind[] = ['public', 'personal', 'private']

export class DestinationError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'DestinationError'
  }
}

function finite(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value.filter((entry): entry is string => typeof entry === 'string' && entry.trim().length > 0)
}

/** Validate and normalise a descriptor. Throws DestinationError with one clear reason. */
export function normalizeDestination(raw: DestinationDescriptor): DestinationDescriptor {
  const id = typeof raw.id === 'string' ? raw.id.trim() : ''
  if (!/^[a-z0-9][a-z0-9-]{1,63}$/.test(id)) throw new DestinationError(`Invalid destination id: ${String(raw.id)}`)
  const name = typeof raw.name === 'string' ? raw.name.trim() : ''
  if (!name) throw new DestinationError(`Destination ${id} needs a name`)
  if (!DESTINATION_CATEGORIES.includes(raw.category)) throw new DestinationError(`Destination ${id} has an unknown category`)
  if (!DESTINATION_KINDS.includes(raw.kind)) throw new DestinationError(`Destination ${id} has an unknown kind`)
  const blueprintId = typeof raw.blueprintId === 'string' && raw.blueprintId.trim() ? raw.blueprintId.trim() : id
  const spawn = raw.spawn ?? { x: 0, y: 0, z: 0 }
  const sx = finite(spawn.x)
  const sy = finite(spawn.y)
  const sz = finite(spawn.z)
  if (sx === null || sy === null || sz === null) throw new DestinationError(`Destination ${id} has an invalid spawn point`)
  const presenceScope = PRESENCE_SCOPE_KINDS.includes(raw.presenceScope) ? raw.presenceScope : 'public'
  const streamRadius = finite(raw.streamRadius)
  if (streamRadius === null || streamRadius <= 0) throw new DestinationError(`Destination ${id} needs a positive stream radius`)
  return {
    id,
    name,
    category: raw.category,
    kind: raw.kind,
    blueprintId,
    spawn: { x: sx, y: sy, z: sz },
    capabilities: [...new Set(stringList(raw.capabilities))],
    activityIds: [...new Set(stringList(raw.activityIds))],
    presenceScope,
    streamRadius,
  }
}

export class DestinationRegistry {
  private readonly destinations = new Map<string, DestinationDescriptor>()

  register(raw: DestinationDescriptor): DestinationDescriptor {
    const destination = normalizeDestination(raw)
    if (this.destinations.has(destination.id)) throw new DestinationError(`Destination already registered: ${destination.id}`)
    this.destinations.set(destination.id, destination)
    return destination
  }

  /** Register many, all-or-nothing: a duplicate or invalid entry leaves the registry unchanged. */
  registerAll(raws: readonly DestinationDescriptor[]): DestinationDescriptor[] {
    const results: DestinationDescriptor[] = []
    const seen = new Set<string>()
    for (const raw of raws) {
      const destination = normalizeDestination(raw)
      if (this.destinations.has(destination.id) || seen.has(destination.id)) {
        throw new DestinationError(`Destination already registered: ${destination.id}`)
      }
      seen.add(destination.id)
      results.push(destination)
    }
    for (const destination of results) this.destinations.set(destination.id, destination)
    return results
  }

  get(id: string): DestinationDescriptor | undefined {
    return this.destinations.get(id)
  }

  require(id: string): DestinationDescriptor {
    const destination = this.destinations.get(id)
    if (!destination) throw new DestinationError(`Unknown destination: ${id}`)
    return destination
  }

  has(id: string): boolean { return this.destinations.has(id) }

  list(): DestinationDescriptor[] { return [...this.destinations.values()] }

  byCategory(category: DestinationCategory): DestinationDescriptor[] {
    return this.list().filter(destination => destination.category === category)
  }

  /** Destinations exposing a world capability (wardrobe, tryon, velaris, batisse...). */
  withCapability(capability: string): DestinationDescriptor[] {
    return this.list().filter(destination => destination.capabilities.includes(capability))
  }

  get size(): number { return this.destinations.size }
}
