import type { AvatarOutfitPiece } from './avatar'
import { normalizeAvatarModel, type AvatarModelSpec } from './avatarModel'
import type { GarmentKind } from './garment'

export type PresenceAvatarType = 'human' | 'elf' | 'cat' | 'dog'

export interface PresenceAvatar {
  type: PresenceAvatarType
  primary: number
  secondary: number
  /** Public parametric body identity (proportions/palette/hair), server-canonicalised. Never the photo. */
  modelSpec?: AvatarModelSpec | null
  /** Equipped garment pieces other players should draw on the remote avatar. */
  outfit?: AvatarOutfitPiece[]
}

export interface PresenceCompanion {
  name: string
  mode: 'following' | 'waiting' | 'docked'
  accessory: 'none' | 'antenna' | 'visor' | 'halo'
  /** Cosmetic shell/eye/accent colours, sanitised server-side (#rrggbb). */
  shellColor?: string
  eyeColor?: string
  accentColor?: string
}

export interface PresencePet {
  species: 'dog' | 'cat' | 'bird'
  name: string
  coatColor: string
  accessory: 'none' | 'collar' | 'bandana' | 'hat'
}

export interface PresenceVehicle {
  x: number
  z: number
  yaw: number
  speed: number
  driving: true
}

export interface PresencePlayer {
  userId: string
  displayName: string
  position: { x: number; y: number; z: number }
  yaw: number
  room: string | null
  avatar: PresenceAvatar
  /** Remote Luna state, already sanitised by the gateway. */
  companion: PresenceCompanion | null
  /** Remote pets, enriched server-side from the owner's adopted pets. */
  pets: PresencePet[]
  /** Owner's cruiser pose while driving, sanitised by the gateway. */
  vehicle?: PresenceVehicle | null
  /** Server stamp of the last accepted update; older updates are dropped. */
  updatedAt?: number
}

export const PRESENCE_EMOTES = ['wave', 'dance', 'bow', 'clap', 'cheer', 'laugh'] as const
export type PresenceEmote = typeof PRESENCE_EMOTES[number]

export const PRESENCE_ACTIVITIES = ['dance_circle', 'fountain_photo', 'high_five', 'outfit_swaps', 'decorating_together', 'co_shopping'] as const
export type PresenceActivityKind = typeof PRESENCE_ACTIVITIES[number]

export interface PresenceActivityParticipant {
  userId: string
  displayName: string
  joinedAt: number
}

export interface PresenceActivity {
  activityId: string
  kind: PresenceActivityKind
  hostUserId: string
  state: 'lobby' | 'active' | 'complete'
  participants: PresenceActivityParticipant[]
  minParticipants: number
  startedAt: number | null
  completedAt: number | null
}

export interface PresenceSocialMessage {
  id: string
  kind: 'chat' | 'emote'
  userId: string
  displayName: string
  text: string
  emote: PresenceEmote | null
  at: number
}

export type PresenceMessage =
  | { type: 'welcome'; self?: unknown; players?: unknown; activities?: unknown }
  | { type: 'join'; player?: unknown }
  | { type: 'update'; player?: unknown }
  | { type: 'leave'; user_id?: unknown }
  | { type: 'chat'; user_id?: unknown; display_name?: unknown; text?: unknown; at?: unknown }
  | { type: 'emote'; user_id?: unknown; display_name?: unknown; emote?: unknown; at?: unknown }
  | { type: 'object'; object_key?: unknown; kind?: unknown; state?: unknown; user_id?: unknown; at?: unknown }
  | {
      type: 'studio'; user_id?: unknown; at?: unknown
      cursor?: unknown; selection?: unknown; transforms?: unknown
    }
  | { type: 'activity'; event?: unknown; activity?: unknown }
  | { type: 'activity_error'; action?: unknown; error?: unknown }
  | { type: 'world_event'; event?: unknown; day?: unknown; payload?: unknown }
  | { type: 'reconnect'; player?: unknown }

const AVATAR_TYPES: readonly PresenceAvatarType[] = ['human', 'elf', 'cat', 'dog']
const MAX_DISPLAY_NAME = 48
const MAX_ROOM = 96
const MAX_PLAYERS = 128
const MAX_SOCIAL_MESSAGES = 40
const MAX_CHAT_CHARS = 280
const WORLD_LIMIT = 1000

const finite = (value: unknown): number | null => {
  if (typeof value === 'boolean') return null
  const number = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(number) ? number : null
}

const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value))

const text = (value: unknown, limit: number): string =>
  typeof value === 'string' ? value.trim().slice(0, limit) : ''

export function safeColor(value: unknown, fallback: number): number {
  const number = finite(value)
  return number === null ? fallback : Math.round(clamp(number, 0, 0xffffff))
}

const OUTFIT_KINDS: readonly GarmentKind[] = ['top', 'outer', 'dress', 'bottom', 'skirt', 'shoes', 'bag', 'accessory']
const OUTFIT_SLOTS = ['top', 'outer', 'dress', 'bottom', 'shoes', 'bag', 'necklace', 'ring', 'earrings', 'bracelet', 'watch'] as const

const presenceUrl = (value: unknown): string | undefined => {
  if (typeof value !== 'string') return undefined
  const url = value.trim()
  if (!url || url.length > 256 || /\s/.test(url)) return undefined
  return url.startsWith('https://') || (url.startsWith('/') && !url.startsWith('//')) ? url : undefined
}

export function normalizePresenceOutfit(raw: unknown): AvatarOutfitPiece[] {
  if (!Array.isArray(raw)) return []
  const pieces: AvatarOutfitPiece[] = []
  for (const item of raw) {
    if (pieces.length >= 10) break
    if (!item || typeof item !== 'object') continue
    const record = item as Record<string, unknown>
    const kind = record.kind as GarmentKind
    if (!OUTFIT_KINDS.includes(kind)) continue
    const piece: AvatarOutfitPiece = { kind }
    if (typeof record.slot === 'string' && (OUTFIT_SLOTS as readonly string[]).includes(record.slot)) piece.slot = record.slot
    const colour = text(record.color, 24)
    if (colour) piece.color = colour
    const name = text(record.name, 48)
    if (name) piece.name = name
    const fabric = text(record.fabric, 32)
    if (fabric) piece.fabric = fabric
    const ease = finite(record.easeMetres ?? record.ease_metres)
    if (ease !== null) piece.easeMetres = clamp(ease, -0.02, 0.06)
    const imageUrl = presenceUrl(record.image_url)
    if (imageUrl) piece.image_url = imageUrl
    const assetUrl = presenceUrl(record.asset_url)
    if (assetUrl) piece.asset_url = assetUrl
    pieces.push(piece)
  }
  return pieces
}

export function normalizePresenceAvatar(raw: unknown): PresenceAvatar {
  const avatar = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {}
  const type = AVATAR_TYPES.includes(avatar.type as PresenceAvatarType)
    ? avatar.type as PresenceAvatarType
    : 'human'
  const modelSpec = normalizeAvatarModel(avatar.modelSpec ?? avatar.model_spec)
  const outfit = normalizePresenceOutfit(avatar.outfit)
  return {
    type,
    primary: safeColor(avatar.primary, 0x6c5ce7),
    secondary: safeColor(avatar.secondary, 0xa29bfe),
    ...(modelSpec ? { modelSpec } : {}),
    ...(outfit.length ? { outfit } : {}),
  }
}

const COMPANION_MODES = ['following', 'waiting', 'docked'] as const
const COMPANION_ACCESSORIES = ['none', 'antenna', 'visor', 'halo'] as const
const PET_SPECIES = ['dog', 'cat', 'bird'] as const
const PET_ACCESSORIES = ['none', 'collar', 'bandana', 'hat'] as const

const hexColour = (value: unknown): string | undefined => {
  if (typeof value !== 'string') return undefined
  const clean = value.trim().toLowerCase()
  return /^#[0-9a-f]{6}$/.test(clean) ? clean : undefined
}

export function normalizePresenceCompanion(raw: unknown): PresenceCompanion | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const mode = COMPANION_MODES.includes(record.mode as typeof COMPANION_MODES[number]) ? record.mode as PresenceCompanion['mode'] : 'following'
  const accessory = COMPANION_ACCESSORIES.includes(record.accessory as typeof COMPANION_ACCESSORIES[number]) ? record.accessory as PresenceCompanion['accessory'] : 'none'
  const shellColor = hexColour(record.shell_color ?? record.shellColor)
  const eyeColor = hexColour(record.eye_color ?? record.eyeColor)
  const accentColor = hexColour(record.accent_color ?? record.accentColor)
  return {
    name: text(record.name, 24) || 'Luna',
    mode,
    accessory,
    ...(shellColor ? { shellColor } : {}),
    ...(eyeColor ? { eyeColor } : {}),
    ...(accentColor ? { accentColor } : {}),
  }
}

export function normalizePresencePets(raw: unknown): PresencePet[] {
  if (!Array.isArray(raw)) return []
  const pets: PresencePet[] = []
  for (const item of raw) {
    if (pets.length >= 2) break
    if (!item || typeof item !== 'object') continue
    const record = item as Record<string, unknown>
    const species = PET_SPECIES.includes(record.species as typeof PET_SPECIES[number]) ? record.species as PresencePet['species'] : null
    if (!species) continue
    const accessory = PET_ACCESSORIES.includes(record.accessory as typeof PET_ACCESSORIES[number]) ? record.accessory as PresencePet['accessory'] : 'none'
    pets.push({ species, name: text(record.name, 24) || species, coatColor: text(record.coat_color, 16) || '#c9a96e', accessory })
  }
  return pets
}

export function normalizePresencePlayer(raw: unknown): PresencePlayer | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const userId = text(record.user_id ?? record.userId, 128)
  if (!userId) return null
  const position = record.position
  if (!position || typeof position !== 'object') return null
  const coords = position as Record<string, unknown>
  const x = finite(coords.x)
  const y = finite(coords.y)
  const z = finite(coords.z)
  if (x === null || y === null || z === null) return null
  const yaw = finite(record.yaw) ?? 0
  const room = text(record.room, MAX_ROOM)
  return {
    userId,
    displayName: text(record.display_name ?? record.displayName, MAX_DISPLAY_NAME) || 'Neighbour',
    position: {
      x: clamp(x, -WORLD_LIMIT, WORLD_LIMIT),
      y: clamp(y, -5, 200),
      z: clamp(z, -WORLD_LIMIT, WORLD_LIMIT),
    },
    yaw: clamp(yaw, -Math.PI * 4, Math.PI * 4),
    room: room || null,
    avatar: normalizePresenceAvatar(record.avatar),
    companion: normalizePresenceCompanion(record.companion),
    pets: normalizePresencePets(record.pets),
    vehicle: normalizePresenceVehicle(record.vehicle),
    updatedAt: finite(record.updated_at) ?? undefined,
  }
}

export function normalizePresenceVehicle(raw: unknown): PresenceVehicle | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  if (record.driving !== true) return null
  const x = finite(record.x), z = finite(record.z)
  if (x === null || z === null) return null
  return {
    x: clamp(x, -WORLD_LIMIT, WORLD_LIMIT),
    z: clamp(z, -WORLD_LIMIT, WORLD_LIMIT),
    yaw: clamp(finite(record.yaw) ?? 0, -Math.PI * 4, Math.PI * 4),
    speed: clamp(finite(record.speed) ?? 0, 0, 60),
    driving: true,
  }
}

export interface PresenceVector3 { x: number; y: number; z: number }
export interface PresenceStudioTransform {
  id: string
  position?: PresenceVector3
  rotation?: PresenceVector3
  scale?: PresenceVector3
}
export interface PresenceStudioState {
  userId: string
  cursor: PresenceVector3 | null
  selection: string[]
  transforms: PresenceStudioTransform[]
  at: number
}

const vector3 = (raw: unknown): PresenceVector3 | null => {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const x = finite(record.x), y = finite(record.y), z = finite(record.z)
  if (x === null || y === null || z === null) return null
  return {
    x: clamp(x, -WORLD_LIMIT, WORLD_LIMIT),
    y: clamp(y, -WORLD_LIMIT, WORLD_LIMIT),
    z: clamp(z, -WORLD_LIMIT, WORLD_LIMIT),
  }
}

/** Cursor, selection and live transforms from a shared editing session. */
export function normalizePresenceStudio(raw: unknown): PresenceStudioState | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const userId = text(record.user_id, 128)
  if (!userId) return null
  const selection = Array.isArray(record.selection)
    ? record.selection.filter((item): item is string => typeof item === 'string' && item.length > 0).slice(0, 64)
    : []
  const transforms: PresenceStudioTransform[] = []
  if (Array.isArray(record.transforms)) {
    for (const item of record.transforms.slice(0, 50)) {
      if (!item || typeof item !== 'object') continue
      const entry = item as Record<string, unknown>
      const id = text(entry.id, 80)
      if (!id) continue
      const transform: PresenceStudioTransform = { id }
      for (const field of ['position', 'rotation', 'scale'] as const) {
        const value = vector3(entry[field])
        if (value) transform[field] = value
      }
      if (transform.position || transform.rotation || transform.scale) transforms.push(transform)
    }
  }
  return {
    userId,
    cursor: vector3(record.cursor),
    selection,
    transforms,
    at: finite(record.at) ?? Date.now() / 1000,
  }
}

export interface PresenceObjectUpdate {
  objectKey: string
  kind: string
  state: Record<string, string | number | boolean | null>
  userId: string
  at: number
  /** Monotonic shared-row version, when the sender carried one. */
  version?: number
}

const MAX_OBJECT_STATE_KEYS = 24

export function normalizePresenceObject(raw: unknown): PresenceObjectUpdate | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const objectKey = text(record.object_key, 128)
  if (!objectKey || !/^[A-Za-z0-9._:-]+$/.test(objectKey)) return null
  const rawState = record.state && typeof record.state === 'object' ? record.state as Record<string, unknown> : null
  if (!rawState) return null
  const state: Record<string, string | number | boolean | null> = {}
  for (const [key, value] of Object.entries(rawState).slice(0, MAX_OBJECT_STATE_KEYS)) {
    if (!key || key.length > 40) continue
    if (typeof value === 'boolean') state[key] = value
    else if (typeof value === 'number' && Number.isFinite(value)) state[key] = value
    else if (typeof value === 'string') state[key] = value.slice(0, 120)
    else if (value === null) state[key] = null
  }
  const rawVersion = finite(record.version)
  return {
    objectKey,
    kind: text(record.kind, 32),
    state,
    userId: text(record.user_id, 128),
    at: finite(record.at) ?? Date.now() / 1000,
    ...(rawVersion !== null && rawVersion >= 0 ? { version: Math.floor(Math.min(rawVersion, 1_000_000_000)) } : {}),
  }
}

export function normalizePresenceActivity(raw: unknown): PresenceActivity | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const activityId = text(record.activity_id ?? record.activityId, 64)
  if (!activityId) return null
  const kind = PRESENCE_ACTIVITIES.includes(record.kind as PresenceActivityKind)
    ? record.kind as PresenceActivityKind
    : null
  if (!kind) return null
  const hostUserId = text(record.host_user_id ?? record.hostUserId, 128)
  if (!hostUserId) return null
  const state = record.state === 'active' || record.state === 'complete' ? record.state : 'lobby'
  const rawParticipants = Array.isArray(record.participants) ? record.participants : []
  const participants: PresenceActivityParticipant[] = []
  const seen = new Set<string>()
  for (const item of rawParticipants) {
    if (!item || typeof item !== 'object') continue
    const participant = item as Record<string, unknown>
    const userId = text(participant.user_id ?? participant.userId, 128)
    if (!userId || seen.has(userId)) continue
    seen.add(userId)
    participants.push({
      userId,
      displayName: text(participant.display_name ?? participant.displayName, MAX_DISPLAY_NAME) || 'Neighbour',
      joinedAt: finite(participant.joined_at ?? participant.joinedAt) ?? 0,
    })
    if (participants.length >= MAX_PLAYERS) break
  }
  const minParticipants = Math.max(2, Math.min(MAX_PLAYERS, Math.round(finite(record.min_participants) ?? 2)))
  return {
    activityId,
    kind,
    hostUserId,
    state,
    participants,
    minParticipants,
    startedAt: finite(record.started_at ?? record.startedAt),
    completedAt: finite(record.completed_at ?? record.completedAt),
  }
}

/** Select the shared activity to display for a message, or null when it ended. */
export function reducePresenceActivity(
  current: PresenceActivity | null,
  message: PresenceMessage,
): PresenceActivity | null {
  if (!message || typeof message !== 'object') return current
  if (message.type === 'welcome') {
    const activities = Array.isArray(message.activities) ? message.activities : []
    for (const item of activities) {
      const activity = normalizePresenceActivity(item)
      if (activity) return activity
    }
    return null
  }
  if (message.type === 'activity') {
    if (message.event === 'ended') return null
    return normalizePresenceActivity(message.activity) ?? current
  }
  return current
}

export function describeActivityError(raw: unknown): string {
  switch (text(raw, 32)) {
    case 'too_far':
      return 'Move closer to the other player to join.'
    case 'not_active':
      return 'At least two neighbours need to join first.'
    case 'needs_participants':
      return 'At least two neighbours are needed.'
    case 'completed':
      return 'That activity has already finished.'
    case 'not_found':
      return 'That activity is no longer available.'
    case 'already_active':
      return 'Finish your current activity first.'
    case 'too_many_activities':
      return 'The area has too many active activities right now.'
    case 'not_a_participant':
      return 'Only participants can finish this activity.'
    default:
      return 'That activity could not be updated.'
  }
}

/** Apply one server message to the remote-player list without mutating it. */
export function reducePresence(
  players: PresencePlayer[],
  message: PresenceMessage,
): PresencePlayer[] {
  if (!message || typeof message !== 'object') return players
  const mtype = message.type
  if (mtype === 'welcome') {
    const raw = message.players
    if (Array.isArray(raw)) {
      const next: PresencePlayer[] = []
      const seen = new Set<string>()
      for (const item of raw) {
        const player = normalizePresencePlayer(item)
        if (!player || seen.has(player.userId)) continue
        seen.add(player.userId)
        next.push(player)
        if (next.length >= MAX_PLAYERS) break
      }
      return next
    }
    return players
  }
  if (mtype === 'join' || mtype === 'update') {
    const player = normalizePresencePlayer(message.player)
    if (!player) return players
    const index = players.findIndex((existing) => existing.userId === player.userId)
    if (index === -1) {
      if (players.length >= MAX_PLAYERS) return players
      return [...players, player]
    }
    // Reconciliation: if position/yaw/room differ, merge authoritative values.
    const existing = players[index]
    // Delivery is at-least-once and not globally ordered: never let a delayed
    // older update overwrite a newer one.
    if (player.updatedAt !== undefined && existing.updatedAt !== undefined && player.updatedAt < existing.updatedAt) {
      return players
    }
    if (
      existing.position.x !== player.position.x ||
      existing.position.y !== player.position.y ||
      existing.position.z !== player.position.z ||
      existing.yaw !== player.yaw ||
      existing.room !== player.room
    ) {
      const merged: PresencePlayer = {
        ...existing,
        displayName: player.displayName,
        position: {
          ...existing.position,
          x: player.position.x,
          y: player.position.y,
          z: player.position.z,
        },
        yaw: player.yaw,
        room: player.room,
        avatar: player.avatar,
        companion: player.companion,
        pets: player.pets,
        vehicle: player.vehicle,
        updatedAt: player.updatedAt,
      }
      const next = [...players]
      next[index] = merged
      return next
    }
    if (JSON.stringify(existing) === JSON.stringify(player)) return players
    const next = [...players]
    next[index] = player
    return next
  }
  if (mtype === 'leave') {
    const userId = text(message.user_id, 128)
    if (!userId) return players
    const filtered = [...players].filter((p) => p.userId !== userId)
    if (filtered.length === players.length) return players
    return filtered
  }
  if (mtype === 'reconnect') {
    // The server sends this to the reconnecting client about *itself* (the
    // resumed self snapshot); the following `welcome` rebuilds the peer list.
    // Treating it as a remote player made the player see a clone of themself.
    return players
  }
  return players
}

export function normalizePresenceSocial(raw: unknown): PresenceSocialMessage | null {
  if (!raw || typeof raw !== 'object') return null
  const record = raw as Record<string, unknown>
  const kind = record.type
  if (kind !== 'chat' && kind !== 'emote') return null
  const userId = text(record.user_id ?? record.userId, 128)
  if (!userId) return null
  const displayName = text(record.display_name ?? record.displayName, MAX_DISPLAY_NAME) || 'Neighbour'
  const at = finite(record.at) ?? 0
  if (kind === 'chat') {
    const body = text(record.text, MAX_CHAT_CHARS)
    if (!body) return null
    return {
      id: `chat:${userId}:${at}:${body}`,
      kind,
      userId,
      displayName,
      text: body,
      emote: null,
      at,
    }
  }
  const emote = PRESENCE_EMOTES.includes(record.emote as PresenceEmote)
    ? record.emote as PresenceEmote
    : null
  if (!emote) return null
  return {
    id: `emote:${userId}:${at}:${emote}`,
    kind,
    userId,
    displayName,
    text: '',
    emote,
    at,
  }
}

/** Append a chat/emote event, de-duplicating replayed ids and bounding memory. */
export function appendPresenceSocial(
  messages: readonly PresenceSocialMessage[],
  message: PresenceSocialMessage,
): PresenceSocialMessage[] {
  if (messages.some(existing => existing.id === message.id)) return messages as PresenceSocialMessage[]
  return [...messages, message].slice(-MAX_SOCIAL_MESSAGES)
}

/**
 * Convert the gateway HTTP base URL into a scoped presence WebSocket URL.
 * A scope is mandatory: only public spaces (currently the mall) are shared.
 * Authentication rides on the gateway's httpOnly session cookie, which the
 * browser attaches to the handshake, so no token is passed here.
 */
export function presenceWebSocketUrl(
  baseUrl: string,
  _token: string | null | undefined,
  scope: string | null | undefined = 'mall',
): string | null {
  if (!baseUrl || !scope) return null
  try {
    const url = new URL(baseUrl)
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
    url.pathname = '/api/world/presence'
    url.search = ''
    url.hash = ''
    url.searchParams.set('scope', scope)
    return url.toString()
  } catch {
    return null
  }
}
