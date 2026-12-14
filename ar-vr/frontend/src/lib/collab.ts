/**
 * Live collaboration helpers for the Studio editor.
 *
 * Presence is ephemeral: the gateway keeps who is editing, their cursor and
 * their selection for a short TTL. Scene documents merge three-way per object
 * so two editors working on different objects never lose each other's work,
 * while edits to the same object from a stale version surface as a conflict
 * instead of silently overwriting.
 */

export interface CollabPeer {
  user_id: string
  label: string
  color: string
  cursor?: { x: number; y: number; z: number } | null
  selection?: string[]
  updated_at?: number
}

export interface CollabPresence {
  self: string | null
  peers: CollabPeer[]
  activeEditors: string[]
}

export const emptyPresence: CollabPresence = { self: null, peers: [], activeEditors: [] }

/** A peer whose heartbeat is older than this is treated as gone. */
export const COLLAB_PEER_TTL_SECONDS = 25

/**
 * Drop peers whose last heartbeat is older than the TTL. Peers without a
 * timestamp are kept (older gateways), and the local user is never pruned
 * from the active-editor list.
 */
export function pruneCollabPresence(
  presence: CollabPresence,
  now = Date.now() / 1000,
  ttlSeconds = COLLAB_PEER_TTL_SECONDS,
): CollabPresence {
  const peers = presence.peers.filter(peer =>
    typeof peer.updated_at !== 'number' || !Number.isFinite(peer.updated_at) || now - peer.updated_at <= ttlSeconds)
  const peerIds = new Set(peers.map(peer => peer.user_id))
  const activeEditors = presence.activeEditors.filter(id => id === presence.self || peerIds.has(id))
  if (peers.length === presence.peers.length && activeEditors.length === presence.activeEditors.length) return presence
  return { ...presence, peers, activeEditors }
}

/** Merge one heartbeat response into the current presence. */
export function applyPresence(
  current: CollabPresence,
  incoming: { self?: string; peers?: CollabPeer[]; active_editors?: Array<{ user_id: string }> },
  now = Date.now() / 1000,
): CollabPresence {
  const peers = [...(incoming.peers ?? current.peers)]
  return pruneCollabPresence({
    self: incoming.self ?? current.self,
    peers,
    activeEditors: (incoming.active_editors ?? peers.map(peer => ({ user_id: peer.user_id }))).map(editor => editor.user_id),
  }, now)
}

/** People whose cursor should be drawn in the viewport. */
export function visibleCursors(presence: CollabPresence): CollabPeer[] {
  return presence.peers.filter(peer => peer.cursor && Number.isFinite(peer.cursor.x) && Number.isFinite(peer.cursor.z))
}

/** Human-readable editor count for the collaboration badge. */
export function editorBadge(presence: CollabPresence): string {
  const count = presence.activeEditors.length
  if (!count) return 'Only you'
  if (count === 1) return '1 collaborator'
  return `${count} collaborators`
}

interface SceneObjectLike { id?: string; asset_id?: string; [key: string]: unknown }
interface SceneLike { objects?: SceneObjectLike[]; [key: string]: unknown }

const objectKey = (item: SceneObjectLike): string =>
  String(item.id ?? item.asset_id ?? JSON.stringify(item))

/**
 * Client-side three-way merge, the same rule as the gateway: match objects by
 * id, keep whichever side changed relative to the base, and report an object
 * both sides changed differently as a conflict.
 */
export function mergeSceneDocuments<T extends SceneLike>(base: T, local: T, remote: T): { data: T; conflicts: string[] } {
  const toMap = (doc: SceneLike) => new Map((doc.objects ?? []).map(item => [objectKey(item), item]))
  const baseMap = toMap(base)
  const localMap = toMap(local)
  const remoteMap = toMap(remote)
  const keys = [...new Set([...baseMap.keys(), ...localMap.keys(), ...remoteMap.keys()])].sort()
  const objects: SceneObjectLike[] = []
  const conflicts: string[] = []
  for (const key of keys) {
    const baseItem = baseMap.get(key)
    const localItem = localMap.get(key)
    const remoteItem = remoteMap.get(key)
    const localChanged = JSON.stringify(localItem) !== JSON.stringify(baseItem)
    const remoteChanged = JSON.stringify(remoteItem) !== JSON.stringify(baseItem)
    if (localChanged && remoteChanged && JSON.stringify(localItem) !== JSON.stringify(remoteItem)) {
      conflicts.push(key)
      const kept = localItem ?? remoteItem
      if (kept) objects.push(kept)
    } else if (localChanged) {
      if (localItem) objects.push(localItem)
    } else if (remoteChanged) {
      if (remoteItem) objects.push(remoteItem)
    } else if (localItem) {
      objects.push(localItem)
    }
  }
  return { data: { ...remote, objects } as T, conflicts }
}
