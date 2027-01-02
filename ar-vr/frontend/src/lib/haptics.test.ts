import { afterEach, describe, expect, it, vi } from 'vitest'
import { rumbleGamepad } from './haptics'

describe('gamepad rumble (F4.5)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('is a silent no-op without navigator/gamepads (node env)', () => {
    expect(rumbleGamepad('reward')).toBe(false)
  })

  it('plays dual-rumble on the first capable pad', async () => {
    const playEffect = vi.fn(async () => 'ok')
    vi.stubGlobal('navigator', {
      getGamepads: () => [
        null,
        { vibrationActuator: { playEffect } },
      ],
    })
    expect(rumbleGamepad('reward')).toBe(true)
    expect(playEffect).toHaveBeenCalledWith('dual-rumble', expect.objectContaining({
      duration: 220,
      strongMagnitude: 0.55,
    }))
  })

  it('ignores pads without an actuator', () => {
    vi.stubGlobal('navigator', { getGamepads: () => [{ vibrationActuator: undefined }, null] })
    expect(rumbleGamepad('tap')).toBe(false)
  })
})
