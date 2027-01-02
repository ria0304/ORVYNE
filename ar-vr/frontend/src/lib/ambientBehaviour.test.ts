import { describe, expect, it } from 'vitest'
import {
  GREET_COOLDOWN, GREET_RADIUS, GREET_SECONDS, NOTICE_RADIUS, NOTICE_RADIUS_RAIN, RAIN_HURRY,
  createWalkerState, noticeRadius, stepWalkerBehaviour, walkerVisible, wrapAngle,
} from './ambientBehaviour'

const run = (state = createWalkerState(), seconds: number, ctx: { distance: number | null; bearing?: number; weather?: 'clear' | 'rain' }) => {
  for (let t = 0; t < seconds; t += 0.05) stepWalkerBehaviour(state, { dt: 0.05, distance: ctx.distance, bearing: ctx.bearing ?? 0, weather: ctx.weather ?? 'clear' })
  return state
}

describe('stepWalkerBehaviour', () => {
  it('keeps walking at full speed when the player is far or absent', () => {
    expect(run(createWalkerState(), 3, { distance: 40 }).mood).toBe('walking')
    const s = run(createWalkerState(), 3, { distance: null })
    expect(s.mood).toBe('walking')
    expect(s.speedScale).toBeCloseTo(1, 1)
  })

  it('notices a nearby player: slows down and turns the head toward them', () => {
    const s = run(createWalkerState(), 2, { distance: NOTICE_RADIUS - 1, bearing: 0.6 })
    expect(s.mood).toBe('noticing')
    expect(s.speedScale).toBeLessThan(0.6)
    expect(s.headYaw).toBeGreaterThan(0.4)
    expect(s.bodyYaw).toBeCloseTo(0, 1)
  })

  it('limits head and body turn angles', () => {
    const s = run(createWalkerState(), 3, { distance: GREET_RADIUS - 1, bearing: 3 })
    expect(s.headYaw).toBeLessThanOrEqual(1.0 + 1e-6)
    expect(s.bodyYaw).toBeLessThanOrEqual(1.2 + 1e-6)
  })

  it('greets when the player is close: stops, faces them and waves', () => {
    const s = run(createWalkerState(), 1, { distance: GREET_RADIUS - 1, bearing: -0.8 })
    expect(s.mood).toBe('greeting')
    expect(s.speedScale).toBeLessThan(0.1)
    expect(s.bodyYaw).toBeLessThan(-0.4)
    expect(s.wave).toBeGreaterThan(0.8)
  })

  it('stops greeting after a few seconds, then respects the cooldown before greeting again', () => {
    const s = createWalkerState()
    const moods: string[] = []
    const tick = (seconds: number) => {
      for (let t = 0; t < seconds; t += 0.05) { stepWalkerBehaviour(s, { dt: 0.05, distance: 1.5, bearing: 0, weather: 'clear' }); moods.push(s.mood) }
    }
    tick(GREET_SECONDS + 0.5)
    expect(s.mood).toBe('noticing')
    expect(s.cooldown).toBeGreaterThan(GREET_COOLDOWN - 1)
    moods.length = 0
    tick(GREET_COOLDOWN - 2)
    expect(moods).not.toContain('greeting')
    moods.length = 0
    tick(6)
    expect(moods).toContain('greeting')
  })

  it('resumes walking once the player leaves', () => {
    const s = run(createWalkerState(), 2, { distance: 2 })
    run(s, 3, { distance: 30 })
    expect(s.mood).toBe('walking')
    expect(s.speedScale).toBeCloseTo(1, 1)
    expect(s.wave).toBeLessThan(0.05)
  })

  it('hurries in the rain and notices the player at a shorter range', () => {
    expect(noticeRadius('rain')).toBe(NOTICE_RADIUS_RAIN)
    expect(run(createWalkerState(), 3, { distance: null, weather: 'rain' }).speedScale).toBeCloseTo(RAIN_HURRY, 1)
    expect(run(createWalkerState(), 2, { distance: 6, weather: 'rain' }).mood).toBe('walking')
    expect(run(createWalkerState(), 2, { distance: 6, weather: 'clear' }).mood).toBe('noticing')
  })

  it('stays numerically stable with huge or negative dt', () => {
    const s = createWalkerState()
    stepWalkerBehaviour(s, { dt: 5, distance: 2, bearing: 0.2, weather: 'clear' })
    stepWalkerBehaviour(s, { dt: -1, distance: 2, bearing: 0.2, weather: 'clear' })
    for (const v of [s.speedScale, s.headYaw, s.bodyYaw, s.wave, s.cooldown, s.timer]) expect(Number.isFinite(v)).toBe(true)
  })
})

describe('helpers', () => {
  it('thins the crowd after dark but never by more than half', () => {
    const visibleAtNight = Array.from({ length: 17 }, (_, i) => walkerVisible(i, 0)).filter(Boolean).length
    expect(visibleAtNight).toBe(9)
    expect(Array.from({ length: 17 }, (_, i) => walkerVisible(i, 1)).every(Boolean)).toBe(true)
  })
  it('wraps angles into [-PI, PI]', () => {
    expect(wrapAngle(3 * Math.PI)).toBeCloseTo(-Math.PI, 6)
    expect(wrapAngle(-0.5)).toBeCloseTo(-0.5, 6)
    expect(Math.abs(wrapAngle(7))).toBeLessThanOrEqual(Math.PI)
  })
})
