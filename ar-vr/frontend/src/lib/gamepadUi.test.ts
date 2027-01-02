import { describe, expect, it } from 'vitest'
import {
  bestFocusIndex,
  DEFAULT_GAMEPAD_UI_BINDINGS,
  focusScore,
  normalizeGamepadUiBindings,
} from './gamepadUi'

describe('gamepad UI navigation', () => {
  it('normalizes bindings and rejects invalid button indices', () => {
    const bindings = normalizeGamepadUiBindings({ up: -1, down: 99, left: '14', activate: 2.9, back: null })
    expect(bindings.up).toBe(DEFAULT_GAMEPAD_UI_BINDINGS.up)
    expect(bindings.down).toBe(DEFAULT_GAMEPAD_UI_BINDINGS.down)
    expect(bindings.left).toBe(14)
    expect(bindings.activate).toBe(2)
    expect(bindings.back).toBe(DEFAULT_GAMEPAD_UI_BINDINGS.back)
  })

  it('only considers candidates in the requested direction', () => {
    const current = { left: 0, top: 0, right: 100, bottom: 30 }
    expect(focusScore(current, { left: 200, top: 0, right: 300, bottom: 30 }, 'right')).not.toBeNull()
    expect(focusScore(current, { left: 200, top: 0, right: 300, bottom: 30 }, 'left')).toBeNull()
    expect(focusScore(current, { left: 0, top: 100, right: 100, bottom: 130 }, 'down')).not.toBeNull()
    expect(focusScore(current, { left: 0, top: 100, right: 100, bottom: 130 }, 'up')).toBeNull()
  })

  it('picks the nearest candidate and prefers alignment', () => {
    const current = { left: 0, top: 0, right: 100, bottom: 30 }
    const nearAligned = { left: 110, top: 0, right: 200, bottom: 30 }
    const nearOffset = { left: 110, top: 80, right: 200, bottom: 110 }
    const far = { left: 400, top: 0, right: 500, bottom: 30 }
    expect(bestFocusIndex(current, [far, nearOffset, nearAligned], 'right')).toBe(2)
  })

  it('returns -1 when no candidate lies in that direction', () => {
    const current = { left: 0, top: 0, right: 100, bottom: 30 }
    expect(bestFocusIndex(current, [{ left: -200, top: 0, right: -100, bottom: 30 }], 'right')).toBe(-1)
  })
})
