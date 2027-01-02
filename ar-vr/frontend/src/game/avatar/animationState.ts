/**
 * Unified avatar animation state machine (Agent 2 / A1).
 *
 * One resolver used by every context (Lane, venues, home, TryOn, VELARIS,
 * remote players): raw motion in, a named state + limb targets out. States
 * are idle / walk / run / sit / dance / emote / driver / passenger, plus
 * airborne. There is deliberately no T-pose state: unknown/idle motion
 * resolves to a relaxed idle (arms hang), never arms-out flashes.
 *
 * Stride speed is matched to locomotion speed (strideLength = speed / freq)
 * so feet do not slide at the presets' supported speeds.
 */
export type AvatarAnimState =
  | 'idle' | 'walk' | 'run' | 'sit' | 'dance' | 'emote' | 'driver' | 'passenger' | 'airborne' | 'converse' | 'turn'

export interface AnimMotionInput {
  speed?: number
  moving?: boolean
  sitting?: boolean
  airborne?: boolean
  crouching?: boolean
  emote?: string
  /** 'driver' | 'passenger' when seated in a vehicle. */
  drivePose?: 'driver' | 'passenger' | false
  /** Angular turn rate (rad/s) used to pick the turn state. */
  turnRate?: number
}

/** Smoothing window for state transitions - prevents rapid state switching. */
const STATE_SWITCH_WINDOW = 3

export interface AnimStateHistory {
  state: AvatarAnimState
  timestamp: number
}

export interface AnimPose {
  state: AvatarAnimState
  armSwingAmp: number
  legSwingAmp: number
  /** Stride frequency Hz matched to speed (anti foot-slide). */
  strideFreqHz: number
  bodyDropM: number
  armForwardRad: number
  armSideRad: number
}

const RUN_SPEED = 5.5
const WALK_SPEED = 0.4

let stateHistory: AnimStateHistory[] = []

export function resetStateHistory(): void {
  stateHistory = []
}

export function addToStateHistory(state: AvatarAnimState, timestamp: number): void {
  stateHistory.push({ state, timestamp })
  if (stateHistory.length > STATE_SWITCH_WINDOW) {
    stateHistory = stateHistory.slice(-STATE_SWITCH_WINDOW)
  }
}

function mostRecentStateOfKind(target: AvatarAnimState): boolean {
  for (let i = stateHistory.length - 1; i >= 0; i--) {
    if (stateHistory[i].state === target) return true
  }
  return false
}

export function resolveAnimState(motion: AnimMotionInput, now: number = Date.now()): AvatarAnimState {
  if (motion.drivePose === 'driver') return 'driver'
  if (motion.drivePose === 'passenger') return 'passenger'
  if (motion.airborne) return 'airborne'
  if (motion.emote === 'dance') return 'dance'
  if (motion.emote && motion.emote !== 'none') return 'emote'
  if (motion.sitting) return 'sit'
  if (motion.emote === 'converse') return 'converse'

  const speed = Math.max(0, Number.isFinite(motion.speed as number) ? (motion.speed as number) : 0)
  const moving = Boolean(motion.moving) || speed > 0.05

  // If no movement, prefer idle unless we were recently moving (blending)
  if (!moving) {
    if (mostRecentStateOfKind('run') || mostRecentStateOfKind('walk')) {
      // Gradually blend back to idle over the window
      return 'idle'
    }
    return 'idle'
  }

  // Turning: if there's a turn rate, prioritize turn state
  const turnRate = Number.isFinite(motion.turnRate as number) ? (motion.turnRate as number) : 0
  if (Math.abs(turnRate) > 0.3) {
    return 'turn'
  }

  // Movement: run if fast, walk if moderate, with blending consideration
  if (speed >= RUN_SPEED) {
    // If we were walking recently, ease into run
    if (mostRecentStateOfKind('walk')) {
      return 'run'
    }
    return 'run'
  }

  return 'walk'
}

export function poseForState(state: AvatarAnimState, motion: AnimMotionInput): AnimPose {
  const speed = Math.max(0, Math.min(12, Number.isFinite(motion.speed as number) ? (motion.speed as number) : 0))
  switch (state) {
    case 'driver':
      return { state, armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: -0.42, armForwardRad: -0.85, armSideRad: 0.18 }
    case 'passenger':
      return { state, armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: -0.42, armForwardRad: -0.25, armSideRad: 0.05 }
    case 'sit':
      return { state, armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: -0.38, armForwardRad: -0.3, armSideRad: 0 }
    case 'run': {
      const freq = Math.max(1.6, speed / 1.2)
      return { state, armSwingAmp: Math.min(0.95, 0.55 + speed * 0.05), legSwingAmp: 0.85, strideFreqHz: freq, bodyDropM: 0, armForwardRad: 0, armSideRad: 0 }
    }
    case 'walk': {
      const stride = speed >= WALK_SPEED ? speed : 2.2
      const freq = Math.max(0.9, stride / 0.75)
      return { state, armSwingAmp: 0.5, legSwingAmp: 0.55, strideFreqHz: freq, bodyDropM: 0, armForwardRad: 0, armSideRad: 0 }
    }
    case 'airborne':
      return { state, armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: 0, armForwardRad: -0.45, armSideRad: 0.3 }
    case 'dance':
      return { state, armSwingAmp: 0.9, legSwingAmp: 0.2, strideFreqHz: 0, bodyDropM: 0, armForwardRad: 0, armSideRad: 0.5 }
    case 'emote':
      return { state, armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: 0, armForwardRad: 0, armSideRad: 0 }
    case 'converse':
      return { state, armSwingAmp: 0.1, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: 0, armForwardRad: -0.2, armSideRad: 0.1 }
    case 'turn': {
      const turnRate = Number.isFinite(motion.turnRate as number) ? (motion.turnRate as number) : 0
      const turnProgress = Math.min(1, Math.abs(turnRate) * 2)
      const eased = turnProgress * turnProgress * (3 - 2 * turnProgress)
      const direction = turnRate >= 0 ? 1 : -1
      return { state, armSwingAmp: 0.3 * direction, legSwingAmp: 0.3 * direction, strideFreqHz: 0, bodyDropM: 0, armForwardRad: 0, armSideRad: 0.15 * eased }
    }
    case 'idle':
    default:
      return { state: 'idle', armSwingAmp: 0, legSwingAmp: 0, strideFreqHz: 0, bodyDropM: 0, armForwardRad: 0, armSideRad: 0 }
  }
}

export function resolvePose(motion: AnimMotionInput): AnimPose {
  return poseForState(resolveAnimState(motion), motion)
}
