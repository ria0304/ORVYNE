import type { InputState } from '../../lib/player'
import {
  currentGamepadState, gamepadButtonPressed, gamepadFirstPersonIntent,
  type FirstPersonIntent,
} from '../../lib/input'

/**
 * Input controller (extracted from WorldCanvas in Pack 11): keyboard set,
 * pointer-drag look, wheel zoom hookup, touch-held set and the per-frame
 * keyboard+touch+gamepad merge into the shared InputState. All game-side
 * decisions (interact routing, camera modes, autopilot) stay in
 * WorldCanvas via hooks; this class only gathers and merges raw input.
 */

export interface InputHooks {
  isPaused: () => boolean
  isPlayMode: () => boolean
  isPhoto: () => boolean
  isDriving: () => boolean
  interactKey: () => string
  sensitivity: () => number
  southpaw: () => boolean
  onInteract: () => void
  onResetLook: () => void
  onToggleFirst: () => void
  onTogglePhoto: () => void
  onToggleAutopilot: () => void
  onEscapeCamera: () => void
  onToggleDebug: () => void
  onDragLook: (dx: number, dy: number) => void
  onDragPhoto: (dx: number, dy: number) => void
  onPadLook: (intent: FirstPersonIntent) => void
  onWheelPhoto: (deltaY: number) => void
}

const PREVENT = ['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', ' ']

export class InputController {
  readonly touchHeld = new Set<keyof InputState>()
  private pressed = new Set<string>()
  private dragging = false
  private dragMoved = false
  private lastX = 0
  private lastY = 0
  private prevPadButtons: boolean[] = []

  constructor(
    private hooks: InputHooks,
    private element: HTMLElement,
    private input: InputState,
  ) {
    globalThis.addEventListener('keydown', this.key)
    globalThis.addEventListener('keyup', this.key)
    element.addEventListener('pointerdown', this.down)
    element.addEventListener('pointermove', this.move)
    element.addEventListener('pointerup', this.up)
    element.addEventListener('pointercancel', this.up)
    element.addEventListener('wheel', this.onWheel)
  }

  dispose(): void {
    globalThis.removeEventListener('keydown', this.key)
    globalThis.removeEventListener('keyup', this.key)
    this.element.removeEventListener('pointerdown', this.down)
    this.element.removeEventListener('pointermove', this.move)
    this.element.removeEventListener('pointerup', this.up)
    this.element.removeEventListener('pointercancel', this.up)
    this.element.removeEventListener('wheel', this.onWheel)
  }

  setTouch(field: keyof InputState, down: boolean): void {
    if (down) this.touchHeld.add(field)
    else this.touchHeld.delete(field)
  }

  private key = (event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey || event.altKey) return
    const k = event.key.toLowerCase()
    if (PREVENT.includes(k)) event.preventDefault()
    if (event.type === 'keydown') {
      this.pressed.add(k)
      const paused = this.hooks.isPaused()
      if (k === this.hooks.interactKey() && !paused) this.hooks.onInteract()
      if (k === 'r' && !paused) this.hooks.onResetLook()
      if (k === 'v' && !paused && this.hooks.isPlayMode() && !this.hooks.isDriving()) this.hooks.onToggleFirst()
      if (k === 'p' && !paused && this.hooks.isPlayMode()) this.hooks.onTogglePhoto()
      if (k === 't' && this.hooks.isDriving()) this.hooks.onToggleAutopilot()
      if (k === 'escape') this.hooks.onEscapeCamera()
      if (event.key === 'F9') {
        event.preventDefault()
        this.hooks.onToggleDebug()
      }
    } else {
      this.pressed.delete(k)
    }
    this.input.forward = this.pressed.has('w') || this.pressed.has('arrowup')
    this.input.backward = this.pressed.has('s') || this.pressed.has('arrowdown')
    this.input.left = this.pressed.has('a') || this.pressed.has('arrowleft')
    this.input.right = this.pressed.has('d') || this.pressed.has('arrowright')
    this.input.sprint = this.pressed.has('shift')
    this.input.jump = this.pressed.has(' ')
  }

  private down = (event: PointerEvent) => {
    if (event.button !== 0) return
    this.dragging = true
    this.dragMoved = false
    this.lastX = event.clientX
    this.lastY = event.clientY
    ;(event.target as HTMLElement).setPointerCapture?.(event.pointerId)
  }

  private move = (event: PointerEvent) => {
    if (!this.dragging) return
    const dx = event.clientX - this.lastX
    const dy = event.clientY - this.lastY
    if (Math.abs(dx) + Math.abs(dy) > 2) this.dragMoved = true
    if (this.dragMoved && this.hooks.isPlayMode()) {
      if (this.hooks.isPhoto()) this.hooks.onDragPhoto(dx, dy)
      else this.hooks.onDragLook(dx, dy)
    }
    this.lastX = event.clientX
    this.lastY = event.clientY
  }

  private up = () => { this.dragging = false; this.dragMoved = false }

  private onWheel = (event: WheelEvent) => {
    this.hooks.onWheelPhoto(event.deltaY)
  }

  /**
   * Per-frame merge: keyboard set + touch set + gamepad (southpaw swaps
   * move/look sticks) into the shared InputState. Gamepad look and the
   * interact button route through hooks so camera/photo decisions stay
   * with the owner.
   */
  poll(dt: number): void {
    const padRaw = currentGamepadState()
    const pad = this.hooks.southpaw() && padRaw.connected
      ? { ...padRaw, move: padRaw.look, look: padRaw.move }
      : padRaw
    if (pad.connected && !this.hooks.isPaused()) {
      const intent = gamepadFirstPersonIntent(pad, dt)
      this.hooks.onPadLook(intent)
      if (gamepadButtonPressed(pad, 0, this.prevPadButtons)) this.hooks.onInteract()
    }
    this.prevPadButtons = pad.buttons

    const touch = this.touchHeld
    const padMove = pad.connected ? pad.move : null
    const pressed = this.pressed
    this.input.forward = pressed.has('w') || pressed.has('arrowup') || touch.has('forward') || (padMove !== null && padMove.y < -0.25)
    this.input.backward = pressed.has('s') || pressed.has('arrowdown') || touch.has('backward') || (padMove !== null && padMove.y > 0.25)
    this.input.left = pressed.has('a') || pressed.has('arrowleft') || touch.has('left') || (padMove !== null && padMove.x < -0.25)
    this.input.right = pressed.has('d') || pressed.has('arrowright') || touch.has('right') || (padMove !== null && padMove.x > 0.25)
    this.input.sprint = pressed.has('shift') || touch.has('sprint') || (pad.connected && pad.triggers.right > 0.2)
    this.input.jump = pressed.has(' ')
    this.input.crouch = pressed.has('c') || touch.has('crouch')
  }
}
