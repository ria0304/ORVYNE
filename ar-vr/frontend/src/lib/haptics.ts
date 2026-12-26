/**
 * Gamepad haptics (Pack 4, F4.5).
 *
 * Best-effort dual-rumble on rewards and confirmations. Every browser and
 * most headless/synthetic pads lack vibration actuators — absence is a
 * silent no-op, never an error. The haptic pattern is short and gentle.
 */

export type RumblePattern = 'tap' | 'reward' | 'levelup'

const PATTERNS: Record<RumblePattern, { duration: number; strongMagnitude: number; weakMagnitude: number }> = {
  tap: { duration: 60, strongMagnitude: 0.25, weakMagnitude: 0.4 },
  reward: { duration: 220, strongMagnitude: 0.55, weakMagnitude: 0.8 },
  levelup: { duration: 380, strongMagnitude: 0.7, weakMagnitude: 0.9 },
}

/** Rumble the first connected gamepad that supports it. Returns success. */
export function rumbleGamepad(pattern: RumblePattern = 'tap'): boolean {
  try {
    if (typeof navigator === 'undefined' || typeof navigator.getGamepads !== 'function') return false
    const pads = navigator.getGamepads()
    for (const pad of pads) {
      const actuator = (pad as Gamepad | null)?.vibrationActuator
      if (!actuator || typeof actuator.playEffect !== 'function') continue
      const spec = PATTERNS[pattern]
      const result = actuator.playEffect('dual-rumble', {
        ...spec,
        startDelay: 0,
      })
      // playEffect returns a Promise in modern browsers; ignore rejections.
      if (result && typeof (result as Promise<unknown>).catch === 'function') {
        ;(result as Promise<unknown>).catch(() => undefined)
      }
      return true
    }
    return false
  } catch {
    return false
  }
}
