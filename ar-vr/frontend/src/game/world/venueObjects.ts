/**
 * Bridge between the game shell's streamed venue interactives and the
 * gateway's per-user persistent object state (`/api/world/objects`).
 *
 * Venue blueprints are pure data (lib/venues3d) and their local state bags use
 * friendly fields (`on`, `open`, `preset`). The gateway owns the authoritative
 * state machine (`world_objects.py`) with the same field names for the kinds we
 * persist, so this module is the single place that maps a local interactive
 * nudge onto a gateway action and back. Keeping it pure means the mapping is
 * unit-tested without a renderer or a network.
 */

/** Object kinds whose state is worth surviving a reload/travel. */
export const PERSISTED_VENUE_KINDS = new Set([
  'door',
  'streetlight',
  'environmental_control',
])

/** A gateway object-state row as returned by `GET /api/world/objects`. */
export interface VenueObjectRow {
  object_key: string
  location_id: string
  kind: string
  state: Record<string, unknown>
  interaction_count?: number
  /** Monotonic shared-row version (same value as interaction_count). */
  version?: number
  shared?: boolean
  last_interacted_at?: string | null
}

/** One gateway interaction request built from a local venue interaction. */
export interface VenueObjectRequest {
  object_key: string
  kind: string
  action: string
  location_id: string
  /** Public-venue state persists once for everyone in the room. */
  shared?: boolean
}

/**
 * The gateway action that performs the same transition the local console does.
 *
 * - streetlight toggles on/off;
 * - environmental controls cycle through the presets;
 * - a door opens when closed and closes when open (locks stay server-side).
 *
 * Unsupported kinds (benches, furniture, service doors, info displays) return
 * null: their behaviour is local/session-only by design, so we never invent a
 * server write for them.
 */
export function venueInteractionRequest(
  destinationId: string,
  objectKey: string,
  kind: string,
  previousState: Record<string, unknown> = {},
): VenueObjectRequest | null {
  if (!PERSISTED_VENUE_KINDS.has(kind)) return null
  const location = (destinationId || '').trim()
  const key = (objectKey || '').trim()
  if (!location || !key) return null
  let action = ''
  if (kind === 'streetlight') action = 'toggle'
  else if (kind === 'environmental_control') action = 'cycle'
  else if (kind === 'door') action = previousState.open === true ? 'close' : 'open'
  if (!action) return null
  return { object_key: key, kind, action, location_id: location, shared: true }
}

/**
 * Index the saved rows for one destination by object key. Rows from any other
 * location are ignored so a venue can never inherit another venue's lights.
 */
export function savedVenueStates(
  rows: readonly VenueObjectRow[] | null | undefined,
  destinationId: string,
): Map<string, Record<string, unknown>> {
  const out = new Map<string, Record<string, unknown>>()
  const location = (destinationId || '').trim()
  if (!location || !rows) return out
  for (const row of rows) {
    if (!row || row.location_id !== location) continue
    if (!row.object_key || !PERSISTED_VENUE_KINDS.has(row.kind)) continue
    out.set(row.object_key, { ...(row.state ?? {}) })
  }
  return out
}
