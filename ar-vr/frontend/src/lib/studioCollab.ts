/**
 * Real-time Studio collaboration state.
 *
 * Pure reducers over the `studio:<creationId>` presence channel: who is in the
 * session, their cursor, selection and live object transforms. The hook owns
 * the socket; this module owns the rules, so simultaneous editing behaviour is
 * testable without a browser or a server.
 *
 * Conflict rule: a transform from a peer is applied to objects you are not
 * editing (your selection is protected while you drag), and the last message
 * wins per object. Durable saves still go through the versioned document and
 * the three-way merge, so live updates can never overwrite unsaved work.
 */

import type { PresenceStudioState, PresenceStudioTransform } from './presence'

export interface StudioCollabPeer extends PresenceStudioState {
  lastSeen: number
}

export interface StudioCollabState {
  peers: Record<string, StudioCollabPeer>
}

export const emptyStudioCollab: StudioCollabState = { peers: {} }

/** A peer that has not spoken for this long is dropped from the session. */
export const STUDIO_PEER_TTL_SECONDS = 25

export function applyStudioMessage(
  state: StudioCollabState,
  message: PresenceStudioState,
  now = Date.now() / 1000,
): StudioCollabState {
  return {
    peers: {
      ...state.peers,
      [message.userId]: { ...message, lastSeen: now },
    },
  }
}

export function pruneStudioPeers(state: StudioCollabState, now = Date.now() / 1000): StudioCollabState {
  const peers: Record<string, StudioCollabPeer> = {}
  let changed = false
  for (const [userId, peer] of Object.entries(state.peers)) {
    if (now - peer.lastSeen > STUDIO_PEER_TTL_SECONDS) changed = true
    else peers[userId] = peer
  }
  return changed ? { peers } : state
}

export function studioPeerList(state: StudioCollabState): StudioCollabPeer[] {
  return Object.values(state.peers).sort((a, b) => (a.userId < b.userId ? -1 : 1))
}

/** Cursor markers for the viewport, skipping peers without a live cursor. */
export function studioCursors(state: StudioCollabState): Array<{ user_id: string; label: string; color: string; cursor: { x: number; y: number; z: number } }> {
  const palette = ['#60a5fa', '#f472b6', '#34d399', '#fbbf24', '#a78bfa', '#f87171']
  return studioPeerList(state)
    .filter(peer => peer.cursor)
    .map((peer, index) => ({
      user_id: peer.userId,
      label: peer.userId,
      color: palette[index % palette.length],
      cursor: peer.cursor!,
    }))
}

export interface LiveObjectLike {
  id: string
  position: { x: number; y: number; z: number }
  rotation: { x: number; y: number; z: number }
  scale: { x: number; y: number; z: number }
}

/**
 * Apply peer transforms to objects the local editor is not working on.
 * Returns the same array reference when nothing changed so React can skip.
 */
export function applyLiveTransforms<T extends LiveObjectLike>(
  objects: T[],
  updates: PresenceStudioTransform[],
  protectedIds: ReadonlySet<string>,
): T[] {
  const byId = new Map(updates.map(update => [update.id, update]))
  let changed = false
  const next = objects.map(object => {
    if (protectedIds.has(object.id)) return object
    const update = byId.get(object.id)
    if (!update) return object
    const position = update.position ? { ...update.position } : object.position
    const rotation = update.rotation ? { ...update.rotation } : object.rotation
    const scale = update.scale ? { ...update.scale } : object.scale
    if (JSON.stringify([position, rotation, scale]) === JSON.stringify([object.position, object.rotation, object.scale])) return object
    changed = true
    return { ...object, position, rotation, scale }
  })
  return changed ? next : objects
}

/**
 * Apply every peer's latest transforms in heartbeat-time order, so when two
 * collaborators drag the same object the most recent edit wins deterministically
 * instead of depending on map iteration order. Protected (locally edited)
 * objects are still never touched.
 */
export function applyPeerTransforms<T extends LiveObjectLike>(
  objects: T[],
  peers: readonly StudioCollabPeer[],
  protectedIds: ReadonlySet<string>,
): T[] {
  let next = objects
  const ordered = [...peers].sort((a, b) => (a.at ?? 0) - (b.at ?? 0))
  for (const peer of ordered) {
    if (peer.transforms?.length) next = applyLiveTransforms(next, peer.transforms, protectedIds)
  }
  return next
}
