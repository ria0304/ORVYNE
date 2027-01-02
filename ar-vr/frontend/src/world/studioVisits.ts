/**
 * Studio destinations on the world runtime.
 *
 * The Studio catalogue is the authoritative list of explorable destinations;
 * this host registers each one so entering a 3D venue records a destination
 * session and leaving it ends the session. It adds no XP of its own.
 */
import { DESTINATIONS, type Destination } from '../lib/worldDestinations'
import type { DestinationDescriptor } from './destinationRegistry'
import { createWorldGateway } from './worldGateway'
import { createVenueVisits } from './venueVisits'
import type { WorldServicePort } from './worldRuntime'

function toDescriptor(destination: Destination): DestinationDescriptor {
  return {
    id: destination.id,
    name: destination.name,
    category: destination.category,
    kind: destination.indoor ? 'interior' : 'exterior',
    blueprintId: destination.id,
    spawn: { x: 0, y: 0, z: 0 },
    capabilities: ['studio'],
    activityIds: ['destination-explored'],
    presenceScope: 'public',
    streamRadius: 40,
  }
}

export const STUDIO_DESTINATIONS: readonly DestinationDescriptor[] = DESTINATIONS.map(toDescriptor)

export function createStudioVisits(services: WorldServicePort = createWorldGateway()) {
  return createVenueVisits(STUDIO_DESTINATIONS, services)
}
