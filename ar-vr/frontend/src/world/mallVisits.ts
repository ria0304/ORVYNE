/**
 * The Orvyne Galleria runs through the world runtime as one destination.
 *
 * Its in-mall stations (TryOn, VELARIS, workbenches) are part of the Galleria,
 * so they neither fork nor end the mall session. Entering the building records
 * a session; stepping back outside ends it.
 */
import type { DestinationDescriptor } from './destinationRegistry'
import { createWorldGateway } from './worldGateway'
import { createVenueVisits } from './venueVisits'
import type { WorldServicePort } from './worldRuntime'

export const MALL_DESTINATION_ID = 'mall-galleria'

const MALL_VENUE: DestinationDescriptor = {
  id: MALL_DESTINATION_ID,
  name: 'Orvyne Galleria',
  category: 'commercial',
  kind: 'interior',
  blueprintId: 'orvyne-galleria',
  spawn: { x: 0, y: 0, z: 0 },
  capabilities: ['mall'],
  activityIds: ['destination-explored'],
  presenceScope: 'public',
  streamRadius: 40,
}

export function createMallVisits(services: WorldServicePort = createWorldGateway()) {
  const visits = createVenueVisits([MALL_VENUE], services)
  return {
    ...visits,
    enterMall: (): Promise<void> => visits.enter(MALL_DESTINATION_ID),
  }
}
