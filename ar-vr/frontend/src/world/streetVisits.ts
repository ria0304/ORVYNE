/**
 * Street venues that run through the world runtime. TryOn and the VELARIS
 * atelier: walking in records a destination session, closing the panel ends it.
 */
import { DestinationRegistry } from './destinationRegistry'
import { createWorldGateway } from './worldGateway'
import { WorldRuntime, type WorldServicePort } from './worldRuntime'

export function createStreetVisits(services: WorldServicePort = createWorldGateway()) {
  const registry = new DestinationRegistry()
  registry.register({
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
  })
  registry.register({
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
  })
  const runtime = new WorldRuntime({ registry, services })

  return {
    runtime,
    /** Venues not yet moved onto the runtime are ignored. */
    async enter(venueId: string): Promise<void> {
      if (registry.has(venueId)) await runtime.enter(venueId)
    },
    /** Safe to call when nothing is being visited. */
    leave: (): Promise<void> => runtime.exit(),
    /**
     * Record a real TryOn preview during a street visit. Only fires when the
     * active destination is a TryOn venue, so a home/failed/mock preview never
     * reaches the activity bridge. Returns whether the event was dispatched.
     */
    notifyGarmentTried(payload: Record<string, unknown> = {}): boolean {
      const destinationId = runtime.state.destinationId
      if (!destinationId) return false
      const destination = registry.get(destinationId)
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
