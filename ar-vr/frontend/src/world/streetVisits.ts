/**
 * Street venues that run through the world runtime: the TryOn studio, the
 * VELARIS atelier and Artisan Plaza. Walking in records a destination session,
 * closing the panel ends it.
 */
import type { DestinationDescriptor } from './destinationRegistry'
import { createWorldGateway } from './worldGateway'
import { createVenueVisits } from './venueVisits'
import type { WorldServicePort } from './worldRuntime'

const STREET_VENUES: readonly DestinationDescriptor[] = [
  {
    id: 'tryon-studio',
    name: 'TryOn Fitting Studio',
    category: 'commercial',
    kind: 'interior',
    blueprintId: 'tryon-studio',
    spawn: { x: 0, y: 0, z: 0 },
    capabilities: ['tryon'],
    activityIds: ['destination-explored', 'garment-tried'],
    presenceScope: 'public',
    streamRadius: 20,
  },
  {
    id: 'velaris-atelier',
    name: 'VELARIS Atelier',
    category: 'commercial',
    kind: 'interior',
    blueprintId: 'velaris-atelier',
    spawn: { x: 0, y: 0, z: 0 },
    capabilities: ['velaris'],
    activityIds: ['destination-explored', 'jewellery-created'],
    presenceScope: 'public',
    streamRadius: 20,
  },
  {
    id: 'artisan-plaza',
    name: 'Artisan Plaza',
    category: 'commercial',
    kind: 'interior',
    blueprintId: 'artisan-plaza',
    spawn: { x: 0, y: 0, z: 0 },
    capabilities: ['artisan'],
    activityIds: ['destination-explored', 'creation-saved'],
    presenceScope: 'public',
    streamRadius: 20,
  },
]

export function createStreetVisits(services: WorldServicePort = createWorldGateway()) {
  const visits = createVenueVisits(STREET_VENUES, services)
  const { runtime } = visits

  return {
    ...visits,
    /**
     * Record a real TryOn preview during a street visit. Only fires when the
     * active destination is a TryOn venue, so a home/failed/mock preview never
     * reaches the activity bridge. Returns whether the event was dispatched.
     */
    notifyGarmentTried(payload: Record<string, unknown> = {}): boolean {
      const destinationId = runtime.state.destinationId
      if (!destinationId) return false
      const destination = runtime.registry.get(destinationId)
      if (!destination?.capabilities.includes('tryon')) return false
      runtime.dispatch({
        kind: 'garment.tried',
        source: 'player',
        destinationId,
        payload: { ...payload, destinationKind: destination.kind },
      })
      return true
    },
  }
}
