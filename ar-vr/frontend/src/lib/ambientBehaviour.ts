import type { Weather } from './environment'

/**
 * Reaction rules for ambient city pedestrians. Pure and deterministic so it can be unit-tested without WebGL.
 * These pedestrians are background crowd; the persistent, scheduled inhabitants live in npcs.ts.
 */
export type WalkerMood = 'walking' | 'noticing' | 'greeting'

export const NOTICE_RADIUS = 7
export const NOTICE_RADIUS_RAIN = 4.5
export const GREET_RADIUS = 3.2
export const GREET_SECONDS = 3
export const GREET_COOLDOWN = 12
export const RAIN_HURRY = 1.35
const HEAD_LIMIT = 1.0
const BODY_LIMIT = 1.2

export interface WalkerBehaviourState {
  mood: WalkerMood
  timer: number
  cooldown: number
  speedScale: number
  headYaw: number
  bodyYaw: number
  wave: number
}

export interface BehaviourContext {
  dt: number
  /** Distance to the player in metres, or null when there is no player. */
  distance: number | null
  /** Angle of the player relative to the walker's heading, radians in [-PI, PI]. */
  bearing: number
  weather: Weather
}

export const createWalkerState = (): WalkerBehaviourState => ({
  mood: 'walking', timer: 0, cooldown: 0, speedScale: 1, headYaw: 0, bodyYaw: 0, wave: 0,
})

export const wrapAngle = (a: number) => {
  let x = (a + Math.PI) % (Math.PI * 2)
  if (x < 0) x += Math.PI * 2
  return x - Math.PI
}

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))
const ease = (current: number, target: number, rate: number, dt: number) => current + (target - current) * (1 - Math.exp(-rate * dt))

/** Fewer pedestrians are out after dark; every other walker "goes indoors". */
export const walkerVisible = (index: number, daylight: number) => daylight > 0.25 || index % 2 === 0

export function noticeRadius(weather: Weather) {
  return weather === 'rain' ? NOTICE_RADIUS_RAIN : NOTICE_RADIUS
}

export function stepWalkerBehaviour(state: WalkerBehaviourState, ctx: BehaviourContext): WalkerBehaviourState {
  const dt = Math.min(Math.max(ctx.dt, 0), 0.1)
  state.cooldown = Math.max(0, state.cooldown - dt)
  const radius = noticeRadius(ctx.weather)
  const near = ctx.distance !== null && ctx.distance < radius
  const close = ctx.distance !== null && ctx.distance < GREET_RADIUS

  if (state.mood === 'greeting') {
    state.timer -= dt
    if (state.timer <= 0 || ctx.distance === null || ctx.distance > GREET_RADIUS + 2) {
      state.cooldown = GREET_COOLDOWN
      state.mood = near ? 'noticing' : 'walking'
    }
  } else if (near) {
    state.mood = close && state.cooldown <= 0 ? 'greeting' : 'noticing'
    if (state.mood === 'greeting') state.timer = GREET_SECONDS
  } else if (ctx.distance === null || ctx.distance > radius + 1.5) {
    state.mood = 'walking'
  }

  const hurry = ctx.weather === 'rain' ? RAIN_HURRY : 1
  const targetSpeed = state.mood === 'greeting' ? 0 : state.mood === 'noticing' ? 0.5 * hurry : hurry
  state.speedScale = ease(state.speedScale, targetSpeed, 6, dt)
  const looking = state.mood !== 'walking' && ctx.distance !== null
  state.headYaw = ease(state.headYaw, looking ? clamp(ctx.bearing, -HEAD_LIMIT, HEAD_LIMIT) : 0, 8, dt)
  state.bodyYaw = ease(state.bodyYaw, state.mood === 'greeting' ? clamp(ctx.bearing, -BODY_LIMIT, BODY_LIMIT) : 0, 5, dt)
  state.wave = ease(state.wave, state.mood === 'greeting' ? 1 : 0, 7, dt)
  return state
}
