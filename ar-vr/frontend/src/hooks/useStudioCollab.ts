/**
 * Real-time Studio collaboration socket.
 *
 * One authenticated presence socket per editing session (`studio:<id>`),
 * carrying cursor, selection and live transforms in both directions. Sends are
 * coalesced to the latest state at a fixed cadence, and the socket reconnects
 * with backoff, so a dropped connection never ends the session.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { BASE_URL, getToken } from '../lib/api'
import { normalizePresenceStudio, presenceWebSocketUrl, type PresenceStudioTransform, type PresenceVector3 } from '../lib/presence'
import { applyStudioMessage, emptyStudioCollab, pruneStudioPeers, studioPeerList, type StudioCollabPeer } from '../lib/studioCollab'

export interface StudioCollabPatch {
  cursor?: PresenceVector3 | null
  selection?: string[]
  transforms?: PresenceStudioTransform[]
}

export interface StudioCollab {
  peers: StudioCollabPeer[]
  connected: boolean
  send: (patch: StudioCollabPatch) => void
}

/** Latest state wins; the socket is written at most this often. */
export const SEND_INTERVAL_MS = 80
/** A quiet session still sends its state so peers can prune it accurately. */
export const HEARTBEAT_MS = 5000

export function useStudioCollab(creationId: string | null, enabled: boolean): StudioCollab {
  const [peers, setPeers] = useState<StudioCollabPeer[]>([])
  const [connected, setConnected] = useState(false)
  const socketRef = useRef<WebSocket | null>(null)
  const stateRef = useRef(emptyStudioCollab)
  const latestRef = useRef<StudioCollabPatch>({})
  const dirtyRef = useRef(false)

  const send = useCallback((patch: StudioCollabPatch) => {
    latestRef.current = { ...latestRef.current, ...patch }
    dirtyRef.current = true
  }, [])

  useEffect(() => {
    if (!enabled || !creationId) {
      setPeers([])
      setConnected(false)
      return
    }
    const url = presenceWebSocketUrl(BASE_URL, getToken(), `studio:${creationId}`)
    if (!url || typeof WebSocket === 'undefined') return

    let active = true
    let socket: WebSocket | null = null
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let sendTimer: ReturnType<typeof setInterval> | undefined
    let heartbeatTimer: ReturnType<typeof setInterval> | undefined
    let attempt = 0
    stateRef.current = emptyStudioCollab
    latestRef.current = {}
    dirtyRef.current = false

    const flush = (force = false) => {
      if (!active || !socket || socket.readyState !== WebSocket.OPEN) return
      if (!dirtyRef.current && !force) return
      dirtyRef.current = false
      try {
        socket.send(JSON.stringify({ type: 'studio', ...latestRef.current }))
      } catch {
        dirtyRef.current = true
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
        if (!active) { socket?.close(); return }
        attempt = 0
        socketRef.current = socket
        setConnected(true)
        flush(true)
      }
      socket.onmessage = event => {
        if (!active || typeof event.data !== 'string') return
        try {
          const message = JSON.parse(event.data) as Record<string, unknown>
          if (message.type !== 'studio') return
          const normalized = normalizePresenceStudio(message)
          if (!normalized) return
          stateRef.current = applyStudioMessage(stateRef.current, normalized)
          setPeers(studioPeerList(stateRef.current))
        } catch {
          /* malformed frames are ignored */
        }
      }
      socket.onclose = () => {
        if (socketRef.current === socket) socketRef.current = null
        setConnected(false)
        if (!active) return
        attempt = Math.min(attempt + 1, 5)
        retryTimer = setTimeout(connect, Math.min(500 * 2 ** (attempt - 1), 8000))
      }
      socket.onerror = () => {
        try { socket?.close() } catch { /* ignore */ }
      }
    }

    connect()
    sendTimer = setInterval(() => flush(), SEND_INTERVAL_MS)
    heartbeatTimer = setInterval(() => {
      flush(true)
      const pruned = pruneStudioPeers(stateRef.current)
      if (pruned !== stateRef.current) {
        stateRef.current = pruned
        setPeers(studioPeerList(pruned))
      }
    }, HEARTBEAT_MS)

    return () => {
      active = false
      if (retryTimer) clearTimeout(retryTimer)
      if (sendTimer) clearInterval(sendTimer)
      if (heartbeatTimer) clearInterval(heartbeatTimer)
      if (socketRef.current === socket) socketRef.current = null
      try { socket?.close() } catch { /* ignore */ }
      setPeers([])
      setConnected(false)
    }
  }, [creationId, enabled])

  return { peers, connected, send }
}
