/**
 * Bridge between the Lane's 3D destination sites and the headless
 * `src/world` runtime (Priority 1: one world-state model).
 *
 * The runtime owns destination identity, session lifecycle, world events and
 * activity progression; the 3D game owns geometry and movement. This adapter
 * seeds the runtime registry from the same `DESTINATION_SITES` the buildings
 * are built from, so the two can never disagree about what a destination is
 * called or where it lives.
 */

import { DestinationRegistry } from '../../world/destinationRegistry'
import { WorldRuntime, type WorldRuntimeOptions } from '../../world/worldRuntime'
import { DESTINATION_SITES } from './destinations'

/** Registry of every streamed Lane/city destination plus the player's home. */
export function laneDestinationRegistry(): DestinationRegistry {
  const registry = new DestinationRegistry()
  registry.register({
    id: 'orvyne-home',
    name: 'Your Home',
    category: 'residential',
    kind: 'home',
    blueprintId: 'lane-home',
    spawn: { x: 0, y: 0, z: 11 },
    capabilities: ['wardrobe', 'mirror', 'luna', 'home-build'],
    activityIds: [],
    presenceScope: 'personal',
    streamRadius: 30,
  })
  registry.registerAll(
    DESTINATION_SITES.map(site => ({
      id: site.destinationId,
      name: site.name,
      category: site.category,
      kind: 'interior' as const,
      blueprintId: site.destinationId,
      spawn: { x: site.cellOrigin.x, y: 0, z: site.cellOrigin.z },
      capabilities: ['luna'],
      activityIds: [],
      presenceScope: 'public' as const,
      streamRadius: 40,
    })),
  )
  return registry
}

/** A world runtime preloaded with the Lane's destinations. */
export function createLaneWorldRuntime(options: WorldRuntimeOptions = {}): WorldRuntime {
  return new WorldRuntime({
    ...options,
    registry: options.registry ?? laneDestinationRegistry(),
  })
}
