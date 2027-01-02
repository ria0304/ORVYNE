/**
 * Version ordering for shared world-object broadcasts.
 *
 * Two visitors can interact with the same venue object at nearly the same
 * time, and presence messages can arrive out of order. Each broadcast carries
 * the server's monotonic row version plus a per-client nonce; an update is
 * only applied when it is newer than everything already applied for that key.
 */

export interface RemoteObjectUpdate {
  state: Record<string, string | number | boolean | null>
  userId: string
  nonce: number
  version?: number
}

export interface RemoteObjectSeen {
  nonce: number
  version: number
}

export interface RemoteObjectDecision extends RemoteObjectSeen {
  accept: boolean
}

/** Decide whether one broadcast should be applied, and the state to remember. */
export function acceptRemoteObjectUpdate(seen: RemoteObjectSeen, update: RemoteObjectUpdate): RemoteObjectDecision {
  if (seen.nonce >= update.nonce) return { ...seen, accept: false }
  const nonce = update.nonce
  if (typeof update.version === 'number' && update.version <= seen.version) {
    return { nonce, version: seen.version, accept: false }
  }
  const version = typeof update.version === 'number' ? update.version : seen.version
  return { nonce, version, accept: true }
}
