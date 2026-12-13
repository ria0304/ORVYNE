import { useCallback, useEffect, useRef, useState } from 'react'
import type { MutableRefObject } from 'react'
import { BASE_URL, getToken } from '../lib/api'
import {
  appendPresenceSocial,
  describeActivityError,
  normalizePresenceObject,
  normalizePresencePlayer,
  normalizePresenceSocial,
  presenceWebSocketUrl,
  reducePresence,
  reducePresenceActivity,
  type PresenceActivity,
  type PresenceActivityKind,
  type PresenceAvatar,
  type PresenceCompanion,
  type PresenceEmote,
  type PresenceMessage,
  type PresenceObjectUpdate,
  type PresencePlayer,
  type PresenceSocialMessage,
} from '../lib/presence'
import type { PlayerState } from '../lib/player'

export interface UsePresenceOptions {
  playerRef: MutableRefObject<PlayerState>
  avatar: PresenceAvatar
  displayName?: string
  roomId?: string | null
  /** Public space to share; private homes must not pass a scope. */
  scope?: string
  enabled?: boolean
  /** How often the local position is published. Remote updates are event-driven. */
  sendIntervalMs?: number
  /**
   * Cosmetic Luna identity to share with the neighbourhood. Only name, palette,
   * accessory and a coarse mode are sent; the gateway strips it entirely when
   * the owner disabled sharing.
   */
  companion?: PresenceCompanion | null
  /** Receives shared world-object state changes from other people in scope. */
  onObjectUpdate?: (update: PresenceObjectUpdate) => void
}

export interface PresenceState {
  players: PresencePlayer[]
  messages: PresenceSocialMessage[]
  connected: boolean
  selfId: string | null
  activity: PresenceActivity | null
  activityError: string
  sendChat: (text: string) => boolean
  sendEmote: (emote: PresenceEmote) => boolean
  sendObjectState: (objectKey: string, kind: string, state: Record<string, unknown>) => boolean
  startActivity: (kind: PresenceActivityKind) => boolean
  joinActivity: (activityId: string) => boolean
  leaveActivity: (activityId: string) => boolean
  finishActivity: (activityId: string) => boolean
  clearActivityError: () => void
}

/**
 * Keep a reconnecting presence socket open while the world is mounted. The
 * hook publishes coarse movement at a low rate and never sends private data.
 */
export function usePresence({
  playerRef,
  avatar,
  displayName,
  roomId,
  scope = 'mall',
  enabled = true,
  sendIntervalMs = 250,
  companion = null,
  onObjectUpdate,
}: UsePresenceOptions): PresenceState {
  const [players, setPlayers] = useState<PresencePlayer[]>([])
  const [messages, setMessages] = useState<PresenceSocialMessage[]>([])
  const [connected, setConnected] = useState(false)
  const [selfId, setSelfId] = useState<string | null>(null)
  const [activity, setActivity] = useState<PresenceActivity | null>(null)
  const [activityError, setActivityError] = useState('')
  const socketRef = useRef<WebSocket | null>(null)
  const avatarRef = useRef(avatar)
  const displayNameRef = useRef(displayName ?? '')
  const roomRef = useRef<string | null>(roomId ?? null)
  const companionRef = useRef<PresenceCompanion | null>(companion)
  const onObjectUpdateRef = useRef(onObjectUpdate)
  onObjectUpdateRef.current = onObjectUpdate
  avatarRef.current = avatar
  displayNameRef.current = displayName ?? ''
  roomRef.current = roomId ?? null
  companionRef.current = companion

  const sendJson = useCallback((payload: Record<string, unknown>) => {
    const socket = socketRef.current
    if (!socket || socket.readyState !== WebSocket.OPEN) return false
    try {
      socket.send(JSON.stringify(payload))
      return true
    } catch {
      return false
    }
  }, [])
  const sendChat = useCallback((body: string) => {
    const message = body.trim().slice(0, 280)
    return message ? sendJson({ type: 'chat', user_id: selfId, text: message }) : false
  }, [sendJson, selfId])
  const sendEmote = useCallback((emote: PresenceEmote) => {
    return sendJson({ type: 'emote', user_id: selfId, emote })
  }, [sendJson, selfId])
  /** Share a world-object state change with everyone in the same scope. */
  const sendObjectState = useCallback((objectKey: string, kind: string, state: Record<string, unknown>) => {
    return sendJson({ type: 'object', object_key: objectKey, kind, state })
  }, [sendJson])
  const startActivity = useCallback((kind: PresenceActivityKind) => {
    return sendJson({ type: 'activity_start', activity: kind })
  }, [sendJson])
  const joinActivity = useCallback((activityId: string) => {
    return sendJson({ type: 'activity_join', activity_id: activityId })
  }, [sendJson])
  const leaveActivity = useCallback((activityId: string) => {
    return sendJson({ type: 'activity_leave', activity_id: activityId })
  }, [sendJson])
  const finishActivity = useCallback((activityId: string) => {
    return sendJson({ type: 'activity_finish', activity_id: activityId })
  }, [sendJson])
  const clearActivityError = useCallback(() => setActivityError(''), [])

  useEffect(() => {
    if (!enabled) return
    const url = presenceWebSocketUrl(BASE_URL, getToken(), scope)
    if (!url || typeof WebSocket === 'undefined') return

    let active = true
    let socket: WebSocket | null = null
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let sendTimer: ReturnType<typeof setInterval> | undefined
    let attempt = 0

    const sendPosition = () => {
      if (!active || !socket || socket.readyState !== WebSocket.OPEN) return
      const player = playerRef.current
      const payload = {
        type: 'update',
        position: { x: player.position.x, y: player.position.y, z: player.position.z },
        yaw: player.yaw,
        room: roomRef.current,
        display_name: displayNameRef.current,
        avatar: avatarRef.current,
        ...(companionRef.current ? { companion: companionRef.current } : {}),
      }
      try {
        socket.send(JSON.stringify(payload))
      } catch {
        /* the socket will close and reconnect */
      }
    }

    const connect = () => {
      if (!active) return
      try {
        socket = new WebSocket(url)
      } catch {
        return
      }
      socket.onopen = () => {
        if (!active) {
          socket?.close()
          return
        }
        attempt = 0
        socketRef.current = socket
        setConnected(true)
        sendPosition()
        if (sendTimer) clearInterval(sendTimer)
        sendTimer = setInterval(sendPosition, Math.max(100, sendIntervalMs))
      }
      socket.onmessage = event => {
        if (!active || typeof event.data !== 'string') return
        let message: PresenceMessage
        try {
          message = JSON.parse(event.data) as PresenceMessage
        } catch {
          return
        }
        if (!message || typeof message !== 'object') return
        if (message.type === 'chat' || message.type === 'emote') {
          const social = normalizePresenceSocial(message)
          if (social) setMessages(current => appendPresenceSocial(current, social))
          return
        }
        if (message.type === 'object') {
          const update = normalizePresenceObject(message)
          if (update) onObjectUpdateRef.current?.(update)
          return
        }
        if (message.type === 'activity_error') {
          setActivityError(describeActivityError(message.error))
          return
        }
        if (message.type === 'activity') {
          setActivityError('')
          setActivity(current => reducePresenceActivity(current, message))
          return
        }
        if (message.type === 'welcome') {
          const self = message.self
          if (self && typeof self === 'object') {
            const rawId = (self as Record<string, unknown>).user_id
            if (typeof rawId === 'string' && rawId) setSelfId(rawId)
          }
          setActivity(current => reducePresenceActivity(current, message))
        }
        if (message.type === 'reconnect') {
          const player = normalizePresencePlayer(message.player)
          if (player) setSelfId(player.userId)
          setPlayers(current => reducePresence(current, message))
          return
        }
        setPlayers(current => reducePresence(current, message))
      }
      socket.onclose = () => {
        if (socketRef.current === socket) socketRef.current = null
        setConnected(false)
        if (sendTimer) {
          clearInterval(sendTimer)
          sendTimer = undefined
        }
        if (!active) return
        attempt = Math.min(attempt + 1, 5)
        retryTimer = setTimeout(connect, Math.min(500 * 2 ** (attempt - 1), 8000))
      }
      socket.onerror = () => {
        try {
          socket?.close()
        } catch {
          /* ignore */
        }
      }
    }

    connect()
    return () => {
      active = false
      if (retryTimer) clearTimeout(retryTimer)
      if (sendTimer) clearInterval(sendTimer)
      if (socketRef.current === socket) socketRef.current = null
      try {
        socket?.close()
      } catch {
        /* ignore */
      }
      setPlayers([])
      setMessages([])
      setConnected(false)
      setActivity(null)
      setActivityError('')
    }
  }, [enabled, playerRef, scope, sendIntervalMs])

  return {
    players, messages, connected, selfId, activity, activityError,
    sendChat, sendEmote, sendObjectState, startActivity, joinActivity, leaveActivity, finishActivity,
    clearActivityError,
  }
}
