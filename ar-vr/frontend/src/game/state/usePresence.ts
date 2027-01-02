import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { BASE_URL } from '../../lib/api'
import { isGuestSession } from '../../lib/auth'
import type { AvatarOutfitPiece } from '../../lib/avatar'
import { normalizeAvatarModel, type AvatarModelSpec } from '../../lib/avatarModel'
import {
  appendPresenceSocial,
  describeActivityError,
  normalizePresenceObject,
  normalizePresenceSocial,
  presenceWebSocketUrl,
  reducePresence,
  reducePresenceActivity,
  type PresenceActivity,
  type PresenceActivityKind,
  type PresenceEmote,
  type PresenceMessage,
  type PresencePlayer,
  type PresenceSocialMessage,
} from '../../lib/presence'
import { gameEmoteToPresence } from '../world/remotePlayers'

/**
 * Game-shell presence client (Priority 4): one authenticated WebSocket to
 * the gateway's presence hub. Scope is `city` on the Lane and
 * `home:<hostUserId>` while visiting — the server validates home scopes
 * against active visit sessions/policies and closes the socket (1008) the
 * moment access is revoked, which the shell answers by ending the visit.
 * Position updates are throttled and only sent when the player actually
 * moved/turned or their published appearance changed; chat/emotes/shared
 * activities ride the same socket.
 */

export interface PresenceSelfAvatar {
  type: 'human' | 'elf' | 'cat' | 'dog'
  primary: number
  secondary: number
  /** Saved parametric body (proportions/palette/hair/face). Never the photo. */
  modelSpec?: AvatarModelSpec | null
  outfit: AvatarOutfitPiece[]
}

export interface PresencePosition {
  x: number
  z: number
  yaw: number
}

/** The gateway drops frames over this many UTF-8 bytes (presence.MAX_MESSAGE_BYTES). */
const MAX_PRESENCE_FRAME_BYTES = 4096

type PresenceModelSpec = Omit<AvatarModelSpec, 'source' | 'limitations' | 'fallback_reason'>

function presenceModelSpec(spec: AvatarModelSpec | null | undefined): PresenceModelSpec | undefined {
  const normalized = normalizeAvatarModel(spec)
  if (!normalized) return undefined
  const { source: _source, limitations: _limitations, fallback_reason: _fallbackReason, glb_url, ...publicSpec } = normalized
  void _source
  void _limitations
  void _fallbackReason
  const safeGlb = typeof glb_url === 'string'
    && glb_url.length <= 512
    && !glb_url.toLowerCase().startsWith('data:')
    && !glb_url.includes('..')
    ? glb_url
    : undefined
  return { ...publicSpec, ...(safeGlb ? { glb_url: safeGlb } : {}) }
}

function presenceOutfit(pieces: readonly AvatarOutfitPiece[]): AvatarOutfitPiece[] {
  return pieces.slice(0, 10).map(piece => {
    const out: AvatarOutfitPiece = { ...piece }
    const fabric = typeof piece.fabric === 'string' ? piece.fabric.trim().slice(0, 32) : ''
    if (fabric) out.fabric = fabric
    else delete out.fabric
    if (typeof piece.easeMetres === 'number' && Number.isFinite(piece.easeMetres)) {
      out.easeMetres = Math.max(-0.02, Math.min(0.06, piece.easeMetres))
    } else {
      delete out.easeMetres
    }
    return out
  })
}

function frameBytes(payload: Record<string, unknown>): number {
  const json = JSON.stringify(payload)
  const Encoder = globalThis.TextEncoder
  return typeof Encoder === 'function' ? new Encoder().encode(json).length : json.length
}

/** The player's own Luna cosmetics as shown to peers (gateway sanitises again). */
export interface PresenceCompanionInput {
  shellColor?: string | null
  eyeColor?: string | null
  accentColor?: string | null
  accessory?: string | null
  drone?: boolean | null
}

const COMPANION_ACCESSORIES = ['none', 'antenna', 'visor', 'halo'] as const

function presenceCompanion(input: PresenceCompanionInput | null | undefined): Record<string, unknown> {
  const hex = (value: string | null | undefined): string | undefined => {
    if (typeof value !== 'string') return undefined
    const clean = value.trim().toLowerCase()
    return /^#[0-9a-f]{6}$/.test(clean) ? clean : undefined
  }
  const accessory = typeof input?.accessory === 'string'
    && (COMPANION_ACCESSORIES as readonly string[]).includes(input.accessory)
    ? input.accessory
    : 'antenna'
  const shell = hex(input?.shellColor)
  const eye = hex(input?.eyeColor)
  const accent = hex(input?.accentColor)
  return {
    name: 'Luna',
    mode: 'following',
    accessory,
    ...(shell ? { shell_color: shell } : {}),
    ...(eye ? { eye_color: eye } : {}),
    ...(accent ? { accent_color: accent } : {}),
  }
}

/** Build the wire update for one position report (pure, unit-tested). */
export function buildPresenceUpdate(
  position: PresencePosition,
  self: { displayName: string; avatar: PresenceSelfAvatar; room?: string; companion?: PresenceCompanionInput | null; vehicle?: { driving: boolean; x: number; z: number; yaw: number; speed?: number } | null },
): Record<string, unknown> {
  const modelSpec = presenceModelSpec(self.avatar.modelSpec)
  const update: Record<string, unknown> = {
    type: 'update',
    position: { x: position.x, y: 0, z: position.z },
    yaw: position.yaw,
    room: self.room ?? 'orvyne-lane',
    display_name: self.displayName.slice(0, 48),
    avatar: {
      type: self.avatar.type,
      primary: self.avatar.primary,
      secondary: self.avatar.secondary,
      ...(modelSpec ? { modelSpec } : {}),
      outfit: presenceOutfit(self.avatar.outfit ?? []),
    },
    companion: presenceCompanion(self.companion),
    vehicle: self.vehicle?.driving
      ? { x: self.vehicle.x, z: self.vehicle.z, yaw: self.vehicle.yaw, speed: self.vehicle.speed ?? 0, driving: true }
      : null,
  }
  // Never let a rich saved body/outfit make the gateway drop the whole frame:
  // shed the bulkiest optional references first and keep the parametric body.
  let guard = 0
  let strippedOutfitUrls = false
  while (frameBytes(update) > MAX_PRESENCE_FRAME_BYTES && guard++ < 40) {
    const avatar = update.avatar as { modelSpec?: PresenceModelSpec; outfit: AvatarOutfitPiece[] }
    if (!strippedOutfitUrls) {
      // Outfit asset/photo URLs ride along for remote rendering, but they are
      // the bulkiest optional references; shed them all before touching the
      // parametric body the player actually needs peers to see.
      for (const piece of avatar.outfit) {
        delete piece.asset_url
        delete piece.image_url
      }
      strippedOutfitUrls = true
      continue
    }
    if (avatar.modelSpec?.glb_url) {
      delete avatar.modelSpec.glb_url
      continue
    }
    if (avatar.modelSpec) {
      delete avatar.modelSpec
      continue
    }
    break
  }
  return update
}

export interface RemoteEmoteEvent {
  emote: string
  nonce: number
}

/** One peer change to a shared venue object (lights, climate, doors). */
export interface RemoteObjectEvent {
  state: Record<string, string | number | boolean | null>
  userId: string
  nonce: number
  /** Shared-row monotonic version carried by the sender, if any. */
  version?: number
}

export interface GamePresence {
  connected: boolean
  players: PresencePlayer[]
  messages: PresenceSocialMessage[]
  activity: PresenceActivity | null
  /** Human-readable note for the last presence failure (never silent). */
  note: string
  remoteEmotes: Record<string, RemoteEmoteEvent>
  /** Latest peer object-state per object key, versioned by `nonce`. */
  remoteObjects: Record<string, RemoteObjectEvent>
  sendChat: (text: string) => void
  sendEmote: (emote: 'wave' | 'twirl' | 'pose' | 'dance') => void
  sendObjectState: (objectKey: string, kind: string, state: Record<string, string | number | boolean | null>, version?: number) => void
  startActivity: (kind: PresenceActivityKind) => void
  joinActivity: (activityId: string) => void
  finishActivity: (activityId: string) => void
  leaveActivity: (activityId: string) => void
}

const UPDATE_MS = 150
const MAX_BACKOFF_MS = 10_000

export function usePresence(input: {
  /** null disables presence entirely (title/avatar screens). */
  scope: string | null
  displayName: string
  avatar: PresenceSelfAvatar
  /** Own Luna cosmetics to publish to peers (colours, accessory). */
  companion?: PresenceCompanionInput | null
  /** Own cruiser snapshot to publish while driving (shared vehicle state). */
  vehicle?: { driving: boolean; x: number; z: number; yaw: number } | null
  positionRef: RefObject<PresencePosition>
  /** Fired for relay world-event notices such as city construction changes. */
  onWorldEvent?: (notice: unknown) => void
  /** Fired once when the server closes a home socket for revoked access. */
  onRevoked?: () => void
}): GamePresence {
  const { scope, displayName, onRevoked } = input
  const [connected, setConnected] = useState(false)
  const [players, setPlayers] = useState<PresencePlayer[]>([])
  const [messages, setMessages] = useState<PresenceSocialMessage[]>([])
  const [activity, setActivity] = useState<PresenceActivity | null>(null)
  const [note, setNote] = useState('')
  const [remoteEmotes, setRemoteEmotes] = useState<Record<string, RemoteEmoteEvent>>({})
  const [remoteObjects, setRemoteObjects] = useState<Record<string, RemoteObjectEvent>>({})

  const socketRef = useRef<WebSocket | null>(null)
  const selfRef = useRef({ displayName: input.displayName, avatar: input.avatar, companion: input.companion ?? null, vehicle: input.vehicle ?? null })
  selfRef.current = { displayName: input.displayName, avatar: input.avatar, companion: input.companion ?? null, vehicle: input.vehicle ?? null }
  const onRevokedRef = useRef(onRevoked)
  onRevokedRef.current = onRevoked
  const onWorldEventRef = useRef(input.onWorldEvent)
  onWorldEventRef.current = input.onWorldEvent
  const emoteNonceRef = useRef(0)
  const objectNonceRef = useRef(0)

  const send = useCallback((payload: Record<string, unknown>) => {
    const socket = socketRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(payload))
    }
  }, [])

  useEffect(() => {
    if (!scope) {
      setConnected(false)
      setPlayers([])
      setActivity(null)
      setRemoteObjects({})
      return
    }
    if (isGuestSession()) {
      setNote('Presence unavailable — sign in again to see neighbours here.')
      return
    }
    const url = presenceWebSocketUrl(BASE_URL, null, scope)
    if (!url) {
      setNote('Presence unavailable — sign in again to see neighbours here.')
      return
    }
    // The scope already isolates who we can see (city / venue / home); the
    // room label follows it so remote observers and reconnect recovery read
    // the same place the player is actually standing in.
    const room = scope.startsWith('venue:')
      ? scope.slice('venue:'.length)
      : scope.startsWith('home:') ? 'home' : 'orvyne-lane'

    let disposed = false
    let socket: WebSocket | null = null
    let retryTimer: number | undefined
    let backoff = 1000
    let lastSent: PresencePosition | null = null
    let lastAvatarSignature: string | null = null
    let lastPingAt = 0
    let replacedCloses = 0
    let openedAt = 0
    let revoked = false

    const connect = () => {
      if (disposed || revoked) return
      socket = new WebSocket(url)
      socketRef.current = socket
      socket.onopen = () => {
        if (disposed) return
        // Only a connection that survived a while counts as replaced-stable;
        // two open tabs otherwise reset the counter and kick each other forever.
        if (Date.now() - openedAt > 30_000) replacedCloses = 0
        openedAt = Date.now()
        backoff = 1000
        setConnected(true)
        setNote('')
        lastSent = null
        lastAvatarSignature = null
      }
      socket.onmessage = event => {
        if (disposed) return
        let message: PresenceMessage
        try {
          message = JSON.parse(String(event.data)) as PresenceMessage
        } catch {
          return
        }
        if (message.type === 'world_event') {
          onWorldEventRef.current?.(message)
          return
        }
        if (message.type === 'chat' || message.type === 'emote') {
          const social = normalizePresenceSocial(message)
          if (social) {
            setMessages(prev => appendPresenceSocial(prev, social))
            if (social.kind === 'emote' && social.emote) {
              emoteNonceRef.current += 1
              const nonce = emoteNonceRef.current
              setRemoteEmotes(prev => ({ ...prev, [social.userId]: { emote: social.emote as string, nonce } }))
            }
          }
          return
        }
        if (message.type === 'object') {
          const update = normalizePresenceObject(message)
          if (update) {
            objectNonceRef.current += 1
            const nonce = objectNonceRef.current
            setRemoteObjects(prev => ({
              ...prev,
              [update.objectKey]: { state: update.state, userId: update.userId, nonce, version: update.version },
            }))
          }
          return
        }
        if (message.type === 'activity_error') {
          setNote(`Shared activity: ${describeActivityError(message.error)}`)
          return
        }
        if (message.type === 'activity') {
          setActivity(prev => reducePresenceActivity(prev, message))
          return
        }
        if (message.type === 'welcome') {
          const welcome = message as { activities?: unknown }
          const acts = Array.isArray(welcome.activities) ? welcome.activities : []
          if (acts.length) {
            setActivity(prev => reducePresenceActivity(prev, { type: 'activity', event: 'joined', activity: acts[0] }))
          }
        }
        setPlayers(prev => reducePresence(prev, message))
      }
      socket.onclose = event => {
        if (disposed) return
        socketRef.current = null
        setConnected(false)
        setPlayers([])
        // 1008 = policy/authentication refusal (revoked visit or ended session).
        // Reconnecting cannot fix it; stop retrying and tell the shell.
        if (event.code === 1008) {
          revoked = true
          if (scope.startsWith('home:')) onRevokedRef.current?.()
          else setNote('Presence unavailable — sign in again to see neighbours here.')
          return
        }
        if (event.code === 4001) {
          // Another connection for this account replaced us. A bounded number
          // of slow retries recovers from a stale socket on a dead gateway,
          // while two genuinely open tabs stop kicking each other.
          replacedCloses += 1
          if (replacedCloses >= 3) {
            setNote('This account is open in another window. Close it or reload to continue here.')
            return
          }
          backoff = Math.max(5000, backoff)
        } else {
          replacedCloses = 0
        }
        retryTimer = globalThis.setTimeout(connect, backoff)
        backoff = Math.min(MAX_BACKOFF_MS, backoff * 2)
      }
      socket.onerror = () => {
        if (!disposed) setNote('Presence connection trouble — retrying quietly.')
      }
    }

    const tick = () => {
      if (disposed || socket?.readyState !== WebSocket.OPEN) return
      const pos = input.positionRef.current
      const moved = !lastSent
        || Math.hypot(pos.x - lastSent.x, pos.z - lastSent.z) > 0.04
        || Math.abs(pos.yaw - lastSent.yaw) > 0.02
      const signature = JSON.stringify(selfRef.current)
      const appearanceChanged = signature !== lastAvatarSignature
      if (moved || appearanceChanged) {
        lastSent = { ...pos }
        lastAvatarSignature = signature
        send(buildPresenceUpdate(pos, { ...selfRef.current, room }))
        return
      }
      // Keepalive: the server closes sockets idle for ORVYNE_WS_RECEIVE_TIMEOUT
      // (120s default), so a player standing still must still prove liveness.
      const now = Date.now()
      if (now - lastPingAt >= 25_000) {
        lastPingAt = now
        send({ type: 'ping' })
      }
    }
    const updateTimer = globalThis.setInterval(tick, UPDATE_MS)
    connect()

    return () => {
      disposed = true
      if (retryTimer !== undefined) globalThis.clearTimeout(retryTimer)
      if (updateTimer !== undefined) globalThis.clearInterval(updateTimer)
      socketRef.current = null
      try { socket?.close() } catch { /* already gone */ }
      setConnected(false)
    }
    // positionRef is a stable ref object; scope/token identity drives reconnects.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope, send])

  const sendChat = useCallback((text: string) => {
    const clean = text.trim().slice(0, 280)
    if (clean) send({ type: 'chat', text: clean })
  }, [send])

  const sendEmote = useCallback((emote: 'wave' | 'twirl' | 'pose' | 'dance') => {
    const wire: PresenceEmote = gameEmoteToPresence(emote)
    send({ type: 'emote', emote: wire })
  }, [send])

  const sendObjectState = useCallback((
    objectKey: string,
    kind: string,
    state: Record<string, string | number | boolean | null>,
    version?: number,
  ) => {
    send({
      type: 'object', object_key: objectKey, kind, state,
      ...(typeof version === 'number' && Number.isFinite(version) ? { version: Math.floor(version) } : {}),
    })
  }, [send])

  const startActivity = useCallback((kind: PresenceActivityKind) => {
    setNote('')
    send({ type: 'activity_start', activity: kind })
  }, [send])

  const joinActivity = useCallback((activityId: string) => {
    send({ type: 'activity_join', activity_id: activityId })
  }, [send])

  const finishActivity = useCallback((activityId: string) => {
    send({ type: 'activity_finish', activity_id: activityId })
  }, [send])

  const leaveActivity = useCallback((activityId: string) => {
    send({ type: 'activity_leave', activity_id: activityId })
  }, [send])

  return {
    connected, players, messages, activity, note, remoteEmotes, remoteObjects,
    sendChat, sendEmote, sendObjectState, startActivity, joinActivity, finishActivity, leaveActivity,
  }
}
