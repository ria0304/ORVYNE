import { useEffect, useRef, type MutableRefObject } from 'react'
import { emptyInput, type InputState } from '../lib/player'
import { readGamepad } from '../lib/input'

export interface ControlHandlers {
  /** E released, or gamepad A. */
  onInteract?: () => void
  /** R pressed, or gamepad X. */
  onRotate?: () => void
  /** F pressed, or gamepad B. */
  onPlace?: () => void
  /** B pressed: enter placement/edit mode. */
  onBuild?: () => void
  /** Delete or Backspace pressed. */
  onRemove?: () => void
  /** F5 or V pressed. */
  onTogglePerspective?: () => void
  /** Digits 1-9, zero-based slot. */
  onHotbar?: (slot: number) => void
  /** I pressed, or gamepad Y. */
  onInventory?: () => void
  /** M pressed: minimap. */
  onMinimap?: () => void
  /** L pressed: talk to Luna. */
  onLuna?: () => void
  /** O pressed, or gamepad Back. */
  onWorld?: () => void
  /** P pressed: saved creations. */
  onCollections?: () => void
  /** G pressed: saved view gallery. */
  onGallery?: () => void
  /** F3 pressed: coordinates. */
  onCoords?: () => void
  /** Escape pressed, or gamepad Start. */
  onEscape?: () => void
  /** Right stick look delta in pixels-equivalent. */
  onLook?: (dx: number, dy: number) => void
  /** Gamepad connection changed. */
  onGamepad?: (connected: boolean, id: string) => void
}

export interface ControlOptions {
  /** True while a modal or pause menu owns the keyboard. */
  blocked?: boolean
  /** Movement written by on-screen touch controls. */
  virtualInput?: MutableRefObject<Partial<InputState>>
  /** Disable gamepad polling for scenes that own the controller themselves. */
  gamepad?: boolean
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

const INPUT_KEYS: Array<keyof InputState> = ['forward', 'backward', 'left', 'right', 'jump', 'sprint', 'crouch']

/** Overlay keys keep working while movement is blocked, so panels can be closed. */
const OVERLAY_KEYS = new Set(['F3', 'KeyI', 'KeyM', 'KeyL', 'KeyO', 'KeyP', 'KeyG'])

/**
 * Tracks keyboard, gamepad and on-screen touch state in one ref (no per-frame
 * React renders) and dispatches one-shot actions. Keyboard and gamepad are
 * merged per input key so releasing one source never cancels the other.
 */
export function usePlayerControls(
  enabled: boolean,
  handlers: ControlHandlers,
  options: ControlOptions = {},
): MutableRefObject<InputState> {
  const input = useRef<InputState>(emptyInput())
  const latest = useRef({ handlers, blocked: !!options.blocked })
  latest.current = { handlers, blocked: !!options.blocked }

  useEffect(() => {
    if (options.blocked) input.current = emptyInput()
  }, [options.blocked])

  useEffect(() => {
    if (!enabled) {
      input.current = emptyInput()
      return
    }

    const keyboard = emptyInput()
    const pad = emptyInput()
    const previousButtons: boolean[] = []
    let padConnected = false
    let padId = ''
    let frame = 0
    const virtual = options.virtualInput

    const sync = () => {
      const touch = virtual?.current ?? {}
      for (const key of INPUT_KEYS) {
        input.current[key] = Boolean(keyboard[key] || pad[key] || touch[key])
      }
    }

    const action = (name: keyof ControlHandlers, ...args: unknown[]) => {
      if (latest.current.blocked) return
      const handler = latest.current.handlers[name] as ((...values: unknown[]) => void) | undefined
      handler?.(...args)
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
        keyboard[key] = true
        sync()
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
        keyboard[key] = false
        sync()
      } else if (e.code === 'KeyE' && !latest.current.blocked && !isTyping(e.target)) {
        latest.current.handlers.onInteract?.()
      }
    }

    const reset = () => {
      Object.assign(keyboard, emptyInput())
      Object.assign(pad, emptyInput())
      sync()
    }

    const pollGamepad = () => {
      frame = requestAnimationFrame(pollGamepad)
      if (options.gamepad === false) return
      const pads = typeof navigator !== 'undefined' && navigator.getGamepads ? Array.from(navigator.getGamepads()) : []
      const state = readGamepad(pads)
      if (state.connected !== padConnected) {
        padConnected = state.connected
        padId = state.id
        latest.current.handlers.onGamepad?.(state.connected, state.id)
      }
      if (!state.connected) {
        if (pad.forward || pad.backward || pad.left || pad.right || pad.jump || pad.sprint || pad.crouch) {
          Object.assign(pad, emptyInput())
          sync()
        }
        previousButtons.length = 0
        return
      }
      pad.forward = state.move.y < -0.25
      pad.backward = state.move.y > 0.25
      pad.left = state.move.x < -0.25
      pad.right = state.move.x > 0.25
      pad.sprint = state.triggers.right > 0.2
      pad.crouch = state.triggers.left > 0.2
      pad.jump = Boolean(state.buttons[0])
      sync()

      const pressed = (index: number) => Boolean(state.buttons[index]) && !previousButtons[index]
      if (!latest.current.blocked) {
        if (pressed(0)) latest.current.handlers.onInteract?.()
        if (pressed(1)) latest.current.handlers.onBuild?.()
        if (pressed(2)) latest.current.handlers.onRotate?.()
        if (pressed(3)) latest.current.handlers.onInventory?.()
        if (pressed(8)) latest.current.handlers.onWorld?.()
        if (pressed(9)) latest.current.handlers.onEscape?.()
      }
      const lookX = state.look.x
      const lookY = state.look.y
      if (Math.abs(lookX) > 0.15 || Math.abs(lookY) > 0.15) {
        latest.current.handlers.onLook?.(lookX * 14, lookY * 10)
      }
      previousButtons.length = state.buttons.length
      state.buttons.forEach((value, index) => { previousButtons[index] = value })
    }

    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', reset)
    frame = requestAnimationFrame(pollGamepad)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', reset)
      reset()
    }
  }, [enabled, options.gamepad, options.virtualInput])

  return input
}
