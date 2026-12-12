/**
 * Shared world-runtime host for a family of venues.
 *
 * Every venue family (street venues, the mall, Studio destinations) enters and
 * leaves destinations through the same runtime. The registry validates every
 * descriptor up front, and an unknown id is ignored rather than invented.
 */
import { DestinationRegistry, type DestinationDescriptor } from './destinationRegistry'
import { WorldRuntime, type WorldServicePort } from './worldRuntime'

export interface VenueVisits {
  runtime: WorldRuntime
  enter(venueId: string): Promise<void>
  leave(): Promise<void>
}

export function createVenueVisits(
  descriptors: readonly DestinationDescriptor[],
  services?: WorldServicePort,
): VenueVisits {
  const registry = new DestinationRegistry()
  registry.registerAll(descriptors)
  const runtime = new WorldRuntime({ registry, services })
  return {
    runtime,
    /** Venues not in this family are ignored. */
    async enter(venueId: string): Promise<void> {
      if (registry.has(venueId)) await runtime.enter(venueId)
    },
    /** Safe to call when nothing is being visited. */
    leave: (): Promise<void> => runtime.exit(),
  }
}
