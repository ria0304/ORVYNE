import { useEffect, useRef, useState, type RefObject } from 'react'
import { isGuestSession } from '../../lib/auth'
import type { MultiplayerPosition } from '../../lib/multiplayer'
import {
  IDLE_MULTIPLAYER_STATE,
  MultiplayerSessionController,
  type MultiplayerSessionState,
} from './multiplayerSession'

/**
 * React binding for the durable multiplayer session controller. Bound to the
 * destination the player is in (null disables it during visits/title) and to
 * the shell's position ref so heartbeats report where the player stands.
 */
export function useMultiplayerSession(input: {
  destinationId: string | null
  positionRef: RefObject<{ x: number; z: number; yaw: number }>
  onResync?: (position: MultiplayerPosition) => void
}): MultiplayerSessionState {
  const { destinationId, positionRef, onResync } = input
  const [state, setState] = useState<MultiplayerSessionState>(IDLE_MULTIPLAYER_STATE)
  const onResyncRef = useRef(onResync)
  onResyncRef.current = onResync

  useEffect(() => {
    if (!destinationId || isGuestSession()) {
      setState(IDLE_MULTIPLAYER_STATE)
      return
    }
    const controller = new MultiplayerSessionController({
      destinationId,
      getPosition: () => positionRef.current,
      onState: next => setState(next),
      onResync: position => onResyncRef.current?.(position),
    })
    void controller.start()
    const handleOnline = () => {
      void controller.onOnline()
    }
    const handleVisibility = () => {
      if (globalThis.document?.visibilityState === 'visible') void controller.onOnline()
    }
    globalThis.addEventListener?.('online', handleOnline)
    globalThis.document?.addEventListener?.('visibilitychange', handleVisibility)
    return () => {
      globalThis.removeEventListener?.('online', handleOnline)
      globalThis.document?.removeEventListener?.('visibilitychange', handleVisibility)
      controller.stop()
    }
  }, [destinationId, positionRef])

  return state
}
