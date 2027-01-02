import { api } from '../../lib/api'
import type { VenueObjectRequest, VenueObjectRow } from '../world/venueObjects'

/**
 * Gateway client for persistent interactive world-object state
 * (`ar-vr/backend/app/world_objects.py`). The game shell uses this to make a
 * venue's lights, climate and doors survive a reload, a reconnect or travel,
 * instead of forgetting them the moment the streamed cell is disposed.
 *
 * Failures are not swallowed here: callers keep their optimistic local state
 * and stay playable offline, but the returned promise rejects so a caller can
 * decide how honest to be about it.
 */

export async function listWorldObjects(locationId?: string): Promise<VenueObjectRow[]> {
  const query = locationId ? `?location_id=${encodeURIComponent(locationId)}` : ''
  const response = await api<{ objects?: VenueObjectRow[] }>(`/api/world/objects${query}`)
  return Array.isArray(response?.objects) ? response.objects : []
}

export async function interactWorldObject(request: VenueObjectRequest): Promise<VenueObjectRow> {
  return api<VenueObjectRow>('/api/world/objects/interact', {
    method: 'POST',
    body: JSON.stringify({
      object_key: request.object_key,
      kind: request.kind,
      action: request.action,
      location_id: request.location_id,
      payload: {},
      shared: request.shared ?? false,
    }),
  })
}
