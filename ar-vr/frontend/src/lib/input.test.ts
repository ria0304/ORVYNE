import { describe, expect, it } from 'vitest'
import { applyGamepadToCamera, classifyTouchGesture, gamepadButtonPressed, gamepadCameraDelta, gamepadFirstPersonIntent, readGamepad, type GamepadState } from './input'

const pad = (overrides: Partial<Gamepad> = {}): Gamepad => ({
  id: 'Test Pad',
  index: 0,
  connected: true,
  mapping: 'standard',
  axes: [0, 0, 0, 0],
  buttons: Array.from({ length: 8 }, () => ({ pressed: false, touched: false, value: 0 })),
  timestamp: 0,
  vibrationActuator: null as unknown as GamepadHapticActuator,
  ...overrides,
} as Gamepad)

describe('gamepad input', () => {
  it('reports disconnected when no pad is present', () => {
    const state = readGamepad([null, undefined])
    expect(state.connected).toBe(false)
    expect(gamepadCameraDelta(state)).toEqual({ forward: 0, strafe: 0, yaw: 0, pitch: 0, zoom: 0 })
  })

  it('applies a deadzone and reads movement axes', () => {
    const state = readGamepad([pad({ axes: [0.1, -0.9, 0.5, 0] })])
    expect(state.connected).toBe(true)
    expect(state.move).toEqual({ x: 0, y: -0.9 })
    const delta = gamepadCameraDelta(state, 4)
    expect(delta.forward).toBeCloseTo(3.6)
    expect(delta.yaw).toBeCloseTo(-0.9)
  })

  it('reads triggers and buttons without inventing input', () => {
    const buttons = Array.from({ length: 8 }, (_, index) => ({ pressed: index === 5, touched: false, value: index === 7 ? 0.8 : 0 }))
    const state = readGamepad([pad({ buttons: buttons as unknown as GamepadButton[] })])
    expect(state.triggers.right).toBe(0.8)
    expect(state.buttons[5]).toBe(true)
    expect(gamepadCameraDelta(state).zoom).toBe(1)
  })
})

describe('gamepad camera pose', () => {
  it('pans the camera and target together', () => {
    const pose = applyGamepadToCamera({ position: [0, 5, 10], target: [0, 0, 0] }, { forward: 4, strafe: 0, yaw: 0, pitch: 0, zoom: 0 }, 0.1)
    expect(pose.position[2]).toBeCloseTo(9.6, 5)
    expect(pose.target[2]).toBeCloseTo(-0.4, 5)
    // Long frames are clamped so a stalled tab cannot teleport the camera.
    const clamped = applyGamepadToCamera({ position: [0, 5, 10], target: [0, 0, 0] }, { forward: 4, strafe: 0, yaw: 0, pitch: 0, zoom: 0 }, 1)
    expect(clamped.target[2]).toBeCloseTo(-0.4, 5)
  })

  it('orbits without changing the distance to the target', () => {
    const before = applyGamepadToCamera({ position: [0, 0, 10], target: [0, 0, 0] }, { forward: 0, strafe: 0, yaw: 0, pitch: 0, zoom: 0 }, 1)
    const after = applyGamepadToCamera(before, { forward: 0, strafe: 0, yaw: 2, pitch: 0, zoom: 0 }, 0.5)
    const length = (pose: { position: number[]; target: number[] }) => Math.hypot(pose.position[0] - pose.target[0], pose.position[1] - pose.target[1], pose.position[2] - pose.target[2])
    expect(length(after)).toBeCloseTo(length(before), 5)
    expect(after.position[0]).not.toBeCloseTo(before.position[0], 2)
  })

  it('clamps dolly distance', () => {
    let pose = { position: [0, 0, 4] as [number, number, number], target: [0, 0, 0] as [number, number, number] }
    for (let i = 0; i < 50; i += 1) pose = applyGamepadToCamera(pose, { forward: 0, strafe: 0, yaw: 0, pitch: 0, zoom: 1 }, 0.1)
    const length = Math.hypot(pose.position[0], pose.position[1], pose.position[2])
    expect(length).toBeGreaterThanOrEqual(2)
  })
})

describe('touch gestures', () => {
  it('orbits with one finger', () => {
    const gesture = classifyTouchGesture([{ id: 1, x: 10, y: 10 }], [{ id: 1, x: 14, y: 7 }])
    expect(gesture).toEqual({ kind: 'orbit', dx: 4, dy: -3 })
  })

  it('pinches with two fingers moving apart', () => {
    const gesture = classifyTouchGesture(
      [{ id: 1, x: 10, y: 10 }, { id: 2, x: 20, y: 10 }],
      [{ id: 1, x: 5, y: 10 }, { id: 2, x: 25, y: 10 }],
    )
    expect(gesture?.kind).toBe('pinch')
    if (gesture?.kind === 'pinch') expect(gesture.scale).toBeGreaterThan(1)
  })

  it('pans with two fingers moving together', () => {
    const gesture = classifyTouchGesture(
      [{ id: 1, x: 10, y: 10 }, { id: 2, x: 20, y: 10 }],
      [{ id: 1, x: 15, y: 14 }, { id: 2, x: 25, y: 14 }],
    )
    expect(gesture).toEqual({ kind: 'pan', dx: 5, dy: 4 })
  })

  it('returns null when nothing moved', () => {
    expect(classifyTouchGesture([{ id: 1, x: 1, y: 1 }], [{ id: 1, x: 1, y: 1 }])).toBeNull()
  })
})

describe('first-person gamepad intent', () => {
  it('returns no intent when disconnected', () => {
    const state = readGamepad([])
    expect(gamepadFirstPersonIntent(state, 0.016)).toEqual({ forward: 0, strafe: 0, yaw: 0, pitch: 0 })
  })

  it('maps the left stick to movement and the right stick to look', () => {
    const state = readGamepad([pad({ axes: [0.5, -1, 1, -1] })])
    const intent = gamepadFirstPersonIntent(state, 1 / 60, 2.8)
    expect(intent.forward).toBeGreaterThan(0)
    expect(intent.strafe).toBeGreaterThan(0)
    expect(intent.yaw).toBeLessThan(0)
    expect(intent.pitch).toBeGreaterThan(0)
  })

  it('clamps long frames and boosts with the right trigger', () => {
    const axes = [0, -1, 0, 0]
    const buttons = Array.from({ length: 8 }, (_, index) => ({ pressed: false, touched: false, value: index === 7 ? 1 : 0 }))
    const normal = gamepadFirstPersonIntent(readGamepad([pad({ axes })]), 1)
    const boosted = gamepadFirstPersonIntent(readGamepad([pad({ axes, buttons: buttons as unknown as GamepadButton[] })]), 1)
    expect(normal.forward).toBeCloseTo(2.8 * 0.1, 5)
    expect(boosted.forward).toBeCloseTo(2.8 * 1.8 * 0.1, 5)
  })

  it('edge-triggers buttons instead of repeating while held', () => {
    const held = readGamepad([pad({ buttons: [{ pressed: true, touched: true, value: 1 }] as unknown as GamepadButton[] })])
    expect(gamepadButtonPressed(held, 0, [])).toBe(true)
    expect(gamepadButtonPressed(held, 0, [true])).toBe(false)
    expect(gamepadButtonPressed(held, 1, [])).toBe(false)
  })
})

describe('gamepad state type', () => {
  it('exposes the documented fields', () => {
    const state: GamepadState = readGamepad([])
    expect(Object.keys(state).sort()).toEqual(['buttons', 'connected', 'id', 'look', 'move', 'triggers'].sort())
  })
})
