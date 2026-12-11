import { useEffect, useRef, type MutableRefObject } from 'react'
import { emptyInput, type InputState } from '../lib/player'

export interface ControlHandlers {
  /** E released. */
  onInteract?: () => void
  /** R pressed. */
  onRotate?: () => void
  /** F pressed. */
  onPlace?: () => void
  /** B pressed: enter placement/edit mode. */
  onBuild?: () => void
  /** Delete or Backspace pressed. */
  onRemove?: () => void
  /** F5 or V pressed. */
  onTogglePerspective?: () => void
  /** Digits 1-9, zero-based slot. */
  onHotbar?: (slot: number) => void
  /** I pressed: inventory. */
  onInventory?: () => void
  /** M pressed: minimap. */
  onMinimap?: () => void
  /** L pressed: talk to Luna. */
  onLuna?: () => void
  /** O pressed: world overview. */
  onWorld?: () => void
  /** P pressed: saved creations. */
  onCollections?: () => void
  /** G pressed: saved view gallery. */
  onGallery?: () => void
  /** F3 pressed: coordinates. */
  onCoords?: () => void
  /** Escape pressed: close a panel or pause. */
  onEscape?: () => void
}

export interface ControlOptions {
  /** True while a modal or pause menu owns the keyboard. */
  blocked?: boolean
}

const isTyping = (t: EventTarget | null) => {
  const el = t as HTMLElement | null
  if (!el || !el.tagName) return false
  return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable
}

const isButton = (t: EventTarget | null) => (t as HTMLElement | null)?.tagName === 'BUTTON'

const MOVEMENT_KEYS: Record<string, keyof InputState> = {
  KeyW: 'forward', ArrowUp: 'forward',
  KeyS: 'backward', ArrowDown: 'backward',
  KeyA: 'left', ArrowLeft: 'left',
  KeyD: 'right', ArrowRight: 'right',
  Space: 'jump',
  ShiftLeft: 'sprint', ShiftRight: 'sprint',
  ControlLeft: 'crouch', KeyC: 'crouch',
}

/** Overlay keys keep working while movement is blocked, so panels can be closed. */
const OVERLAY_KEYS = new Set(['F3', 'KeyI', 'KeyM', 'KeyL', 'KeyO', 'KeyP', 'KeyG'])

/**
 * Tracks keyboard state in a ref (no per-frame React renders) and dispatches
 * one-shot actions. Handlers and the blocked flag are read through a ref, so
 * listeners are bound once per `enabled` change and never go stale.
 */
export function usePlayerControls(
  enabled: boolean,
  handlers: ControlHandlers,
  options: ControlOptions = {},
): MutableRefObject<InputState> {
  const input = useRef<InputState>(emptyInput())
  const latest = useRef({ handlers, blocked: !!options.blocked })
  // Update during render, not in an effect: a key pressed immediately after a
  // panel closes must already see the new blocked state instead of a stale one.
  latest.current = { handlers, blocked: !!options.blocked }

  // Opening a modal/pause menu must not leave the player walking on its own.
  useEffect(() => {
    if (options.blocked) input.current = emptyInput()
  }, [options.blocked])

  useEffect(() => {
    if (!enabled) {
      input.current = emptyInput()
      return
    }

    const down = (e: KeyboardEvent) => {
      if (e.metaKey || e.altKey) return
      if (e.code === 'Escape') {
        e.preventDefault()
        latest.current.handlers.onEscape?.()
        return
      }
      if (isTyping(e.target)) return
      const current = latest.current

      // Hotbar selection is also a keyboard control of the inventory panel.
      if (OVERLAY_KEYS.has(e.code) || /^Digit[1-9]$/.test(e.code)) {
        if (e.repeat) return
        if (e.code === 'F3') {
          e.preventDefault()
          current.handlers.onCoords?.()
        } else if (e.code === 'KeyI') current.handlers.onInventory?.()
        else if (e.code === 'KeyM') current.handlers.onMinimap?.()
        else if (e.code === 'KeyL') current.handlers.onLuna?.()
        else if (e.code === 'KeyO') current.handlers.onWorld?.()
        else if (e.code === 'KeyP') current.handlers.onCollections?.()
        else if (e.code === 'KeyG') current.handlers.onGallery?.()
        else if (/^Digit[1-9]$/.test(e.code)) current.handlers.onHotbar?.(Number(e.code.slice(5)) - 1)
        return
      }

      if (current.blocked) return
      const key = MOVEMENT_KEYS[e.code]
      if (key) {
        if (isButton(e.target) && (e.code === 'Space' || e.code.startsWith('Arrow'))) return
        if (e.code === 'Space' || e.code.startsWith('Arrow')) e.preventDefault()
        input.current[key] = true
        return
      }
      if (e.repeat) return
      if (e.code === 'F5' || e.code === 'KeyV') {
        e.preventDefault()
        current.handlers.onTogglePerspective?.()
      } else if (e.code === 'KeyB') current.handlers.onBuild?.()
      else if (e.code === 'KeyR') current.handlers.onRotate?.()
      else if (e.code === 'KeyF') current.handlers.onPlace?.()
      else if (e.code === 'Delete' || e.code === 'Backspace') {
        e.preventDefault()
        current.handlers.onRemove?.()
      }
    }

    const up = (e: KeyboardEvent) => {
      const key = MOVEMENT_KEYS[e.code]
      if (key) {
        input.current[key] = false
      } else if (e.code === 'KeyE' && !latest.current.blocked && !isTyping(e.target)) {
        latest.current.handlers.onInteract?.()
      }
    }

    const reset = () => {
      input.current = emptyInput()
    }

    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', reset)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', reset)
      reset()
    }
  }, [enabled])

  return input
}
