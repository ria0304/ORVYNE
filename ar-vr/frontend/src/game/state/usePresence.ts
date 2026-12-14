import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { BASE_URL, getToken } from '../../lib/api'
import type { AvatarOutfitPiece } from '../../lib/avatar'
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
 * moved or turned; chat/emotes/shared activities ride the same socket.
 */

export interface PresenceSelfAvatar {
  type: 'human' | 'elf' | 'cat' | 'dog'
  primary: number
  secondary: number
  outfit: AvatarOutfitPiece[]
}

export interface PresencePosition {
  x: number
  z: number
  yaw: number
}

/** Build the wire update for one position report (pure, unit-tested). */
export function buildPresenceUpdate(
  position: PresencePosition,
  self: { displayName: string; avatar: PresenceSelfAvatar; room?: string },
): Record<string, unknown> {
  return {
    type: 'update',
    position: { x: position.x, y: 0, z: position.z },
    yaw: position.yaw,
    room: self.room ?? 'orvyne-lane',
    display_name: self.displayName,
    avatar: {
      type: self.avatar.type,
      primary: self.avatar.primary,
      secondary: self.avatar.secondary,
      outfit: self.avatar.outfit,
    },
    companion: { name: 'Luna', mode: 'following', accessory: 'antenna' },
  }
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
  sendObjectState: (objectKey: string, kind: string, state: Record<string, string | number | boolean | null>) => void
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
  positionRef: RefObject<PresencePosition>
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
  const selfRef = useRef({ displayName: input.displayName, avatar: input.avatar })
  selfRef.current = { displayName: input.displayName, avatar: input.avatar }
  const onRevokedRef = useRef(onRevoked)
  onRevokedRef.current = onRevoked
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
    const token = getToken()
    const url = presenceWebSocketUrl(BASE_URL, token, scope)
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
    let updateTimer: number | undefined
    let backoff = 1000
    let lastSent: PresencePosition | null = null
    let revoked = false

    const connect = () => {
      if (disposed || revoked) return
      socket = new WebSocket(url)
      socketRef.current = socket
      socket.onopen = () => {
        if (disposed) return
        backoff = 1000
        setConnected(true)
        setNote('')
        lastSent = null
      }
      socket.onmessage = event => {
        if (disposed) return
        let message: PresenceMessage
        try {
          message = JSON.parse(String(event.data)) as PresenceMessage
        } catch {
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
              [update.objectKey]: { state: update.state, userId: update.userId, nonce },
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
        // 1008 on a home scope = the gateway revoked this visit (or the
        // session ended). Do not fight it with reconnects; tell the shell.
        if (scope.startsWith('home:') && event.code === 1008) {
          revoked = true
          onRevokedRef.current?.()
          return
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
      if (!moved) return
      lastSent = { ...pos }
      send(buildPresenceUpdate(pos, { ...selfRef.current, room }))
    }
    updateTimer = globalThis.setInterval(tick, UPDATE_MS)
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
  ) => {
    send({ type: 'object', object_key: objectKey, kind, state })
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
