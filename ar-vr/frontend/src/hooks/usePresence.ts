import { useEffect, useRef, useState } from 'react'
import type { MutableRefObject } from 'react'
import { BASE_URL, getToken } from '../lib/api'
import {
  presenceWebSocketUrl,
  reducePresence,
  type PresenceAvatar,
  type PresenceMessage,
  type PresencePlayer,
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
}

export interface PresenceState {
  players: PresencePlayer[]
  connected: boolean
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
}: UsePresenceOptions): PresenceState {
  const [players, setPlayers] = useState<PresencePlayer[]>([])
  const [connected, setConnected] = useState(false)
  const avatarRef = useRef(avatar)
  const displayNameRef = useRef(displayName ?? '')
  const roomRef = useRef<string | null>(roomId ?? null)
  avatarRef.current = avatar
  displayNameRef.current = displayName ?? ''
  roomRef.current = roomId ?? null

  useEffect(() => {
    if (!enabled) return
    const url = presenceWebSocketUrl(BASE_URL, getToken(), scope)
    if (!url || typeof WebSocket === 'undefined') return

    let active = true
    let socket: WebSocket | null = null
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let sendTimer: ReturnType<typeof setInterval> | undefined
    let attempt = 0

    const send = () => {
      if (!active || !socket || socket.readyState !== WebSocket.OPEN) return
      const player = playerRef.current
      const payload = {
        type: 'update',
        position: { x: player.position.x, y: player.position.y, z: player.position.z },
        yaw: player.yaw,
        room: roomRef.current,
        display_name: displayNameRef.current,
        avatar: avatarRef.current,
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
        setConnected(true)
        send()
        if (sendTimer) clearInterval(sendTimer)
        sendTimer = setInterval(send, Math.max(100, sendIntervalMs))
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
        setPlayers(current => reducePresence(current, message))
      }
      socket.onclose = () => {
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
      try {
        socket?.close()
      } catch {
        /* ignore */
      }
      setPlayers([])
      setConnected(false)
    }
  }, [enabled, playerRef, scope, sendIntervalMs])

  return { players, connected }
}
