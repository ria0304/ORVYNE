/**
 * Input abstraction for the venue viewer and world editor.
 *
 * Mouse/keyboard remain the primary controls. This module normalises gamepad
 * state and multi-touch gestures into small, testable values so the 3D
 * components can apply them to the active camera without duplicating logic.
 * Missing controllers are reported as disconnected; nothing is faked.
 */

export interface GamepadState {
  connected: boolean
  id: string
  move: { x: number; y: number }
  look: { x: number; y: number }
  buttons: boolean[]
  triggers: { left: number; right: number }
}

export const DISCONNECTED_GAMEPAD: GamepadState = {
  connected: false,
  id: '',
  move: { x: 0, y: 0 },
  look: { x: 0, y: 0 },
  buttons: [],
  triggers: { left: 0, right: 0 },
}

const deadzone = (value: number, threshold = 0.18): number => (Math.abs(value) < threshold ? 0 : value)

/** Read the first connected standard gamepad. */
export function readGamepad(pads: readonly (Gamepad | null | undefined)[]): GamepadState {
  const pad = pads.find((entry): entry is Gamepad => Boolean(entry?.connected))
  if (!pad) return { ...DISCONNECTED_GAMEPAD, buttons: [] }
  const axes = pad.axes ?? []
  return {
    connected: true,
    id: pad.id ?? 'gamepad',
    move: { x: deadzone(axes[0] ?? 0), y: deadzone(axes[1] ?? 0) },
    look: { x: deadzone(axes[2] ?? 0), y: deadzone(axes[3] ?? 0) },
    buttons: (pad.buttons ?? []).map(button => Boolean(button?.pressed)),
    triggers: {
      left: Number(pad.buttons?.[6]?.value ?? 0),
      right: Number(pad.buttons?.[7]?.value ?? 0),
    },
  }
}

export interface GamepadCameraDelta {
  forward: number
  strafe: number
  yaw: number
  pitch: number
  zoom: number
}

/** Convert a gamepad snapshot to per-frame camera intent (units per second). */
export function gamepadCameraDelta(state: GamepadState, speed = 4): GamepadCameraDelta {
  if (!state.connected) return { forward: 0, strafe: 0, yaw: 0, pitch: 0, zoom: 0 }
  const boost = state.triggers.right > 0.2 ? 2 : 1
  const button = (index: number) => Boolean(state.buttons[index])
  return {
    forward: -state.move.y * speed * boost,
    strafe: state.move.x * speed * boost,
    yaw: -state.look.x * 1.8,
    pitch: -state.look.y * 1.2,
    zoom: (button(5) ? 1 : 0) - (button(4) ? 1 : 0),
  }
}

export interface FirstPersonIntent {
  forward: number
  strafe: number
  yaw: number
  pitch: number
}

/**
 * Convert a gamepad snapshot to first-person movement for one frame.
 * Distances are in metres, angles in radians; long frames are clamped so a
 * stalled tab cannot teleport the player.
 */
export function gamepadFirstPersonIntent(state: GamepadState, dt: number, speed = 2.8): FirstPersonIntent {
  if (!state.connected) return { forward: 0, strafe: 0, yaw: 0, pitch: 0 }
  const step = Math.max(0, Math.min(0.1, dt))
  const boost = state.triggers.right > 0.2 ? 1.8 : 1
  return {
    forward: -state.move.y * speed * boost * step,
    strafe: state.move.x * speed * boost * step,
    yaw: -state.look.x * 1.8 * step,
    pitch: -state.look.y * 1.2 * step,
  }
}

/** Edge-triggered button press: true only on the frame the button goes down. */
export function gamepadButtonPressed(state: GamepadState, index: number, previous: readonly boolean[]): boolean {
  return Boolean(state.buttons[index]) && !previous[index]
}

/** Read the first connected pad, tolerating browsers without the Gamepad API. */
export function currentGamepadState(): GamepadState {
  if (typeof navigator === 'undefined' || typeof navigator.getGamepads !== 'function') {
    return { ...DISCONNECTED_GAMEPAD, buttons: [] }
  }
  try {
    return readGamepad(navigator.getGamepads())
  } catch {
    return { ...DISCONNECTED_GAMEPAD, buttons: [] }
  }
}

export interface PointerSample { id: number; x: number; y: number }

export type TouchGesture =
  | { kind: 'orbit'; dx: number; dy: number }
  | { kind: 'pan'; dx: number; dy: number }
  | { kind: 'pinch'; scale: number; dx: number; dy: number }

/**
 * Classify a two-frame pointer set. One finger orbits, two fingers pinch/pan.
 * Returns null when nothing moved or the gesture is ambiguous.
 */
export function classifyTouchGesture(
  previous: readonly PointerSample[],
  current: readonly PointerSample[],
): TouchGesture | null {
  const before = new Map(previous.map(sample => [sample.id, sample]))
  const after = new Map(current.map(sample => [sample.id, sample]))
  const shared = [...after.keys()].filter(id => before.has(id))
  if (!shared.length) return null
  if (shared.length === 1) {
    const a = before.get(shared[0])!
    const b = after.get(shared[0])!
    const dx = b.x - a.x
    const dy = b.y - a.y
    return dx === 0 && dy === 0 ? null : { kind: 'orbit', dx, dy }
  }
  const [idA, idB] = shared
  const a1 = before.get(idA)!, b1 = before.get(idB)!
  const a2 = after.get(idA)!, b2 = after.get(idB)!
  const spreadBefore = Math.hypot(b1.x - a1.x, b1.y - a1.y) || 1
  const spreadAfter = Math.hypot(b2.x - a2.x, b2.y - a2.y) || 1
  const centreBefore = { x: (a1.x + b1.x) / 2, y: (a1.y + b1.y) / 2 }
  const centreAfter = { x: (a2.x + b2.x) / 2, y: (a2.y + b2.y) / 2 }
  const dx = centreAfter.x - centreBefore.x
  const dy = centreAfter.y - centreBefore.y
  const scale = spreadAfter / spreadBefore
  if (Math.abs(scale - 1) < 0.01 && Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return null
  return Math.abs(scale - 1) >= 0.01
    ? { kind: 'pinch', scale, dx, dy }
    : { kind: 'pan', dx, dy }
}

export interface CameraPose {
  position: [number, number, number]
  target: [number, number, number]
}

/**
 * Apply one frame of gamepad intent to an orbit-style camera pose.
 * Left stick pans target + camera on the ground plane, right stick orbits,
 * triggers dolly. Pure and clamped so it can never flip or collapse the camera.
 */
export function applyGamepadToCamera(pose: CameraPose, delta: GamepadCameraDelta, dt: number): CameraPose {
  const step = Math.max(0, Math.min(0.1, dt))
  const [px, py, pz] = pose.position
  const [tx, ty, tz] = pose.target
  let offset = { x: px - tx, y: py - ty, z: pz - tz }
  const target = { x: tx + delta.strafe * step, y: ty + delta.pitch * step, z: tz - delta.forward * step }
  // Orbit yaw around the world Y axis.
  const yaw = delta.yaw * step
  if (yaw) {
    const cos = Math.cos(yaw), sin = Math.sin(yaw)
    offset = { x: offset.x * cos - offset.z * sin, y: offset.y, z: offset.x * sin + offset.z * cos }
  }
  // Dolly toward or away from the target.
  if (delta.zoom) {
    const length = Math.hypot(offset.x, offset.y, offset.z) || 1
    const factor = Math.max(0.2, Math.min(5, 1 - delta.zoom * step * 0.9))
    const nextLength = Math.max(2, Math.min(40, length * factor))
    const scale = nextLength / length
    offset = { x: offset.x * scale, y: offset.y * scale, z: offset.z * scale }
  }
  return {
    position: [target.x + offset.x, target.y + offset.y, target.z + offset.z],
    target: [target.x, target.y, target.z],
  }
}
