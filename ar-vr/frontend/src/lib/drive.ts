import * as THREE from 'three'

/** Pure driving-feel helpers: chase camera, speed FOV, engine tone. Kept free of the renderer so they are testable. */

export const BASE_FOV = 60
export const MAX_FOV_BOOST = 22

/** Camera field of view for a signed vehicle speed (m/s). Eases off so top speed never fisheyes. */
export function speedFov(speed: number, maxSpeed = 30): number {
  const s = Number.isFinite(speed) ? Math.abs(speed) : 0
  const t = Math.min(1, s / maxSpeed)
  return BASE_FOV + MAX_FOV_BOOST * (1 - (1 - t) * (1 - t))
}

export interface ChasePose { position: THREE.Vector3; target: THREE.Vector3 }

/**
 * Third-person chase camera behind a car at `yaw` (forward is -Z rotated by yaw, matching stepVehicle).
 * Pulls back and rises with speed, and looks slightly ahead of the car.
 */
export function chaseCameraPose(
  car: { x: number; z: number },
  yaw: number,
  speed: number,
  out: ChasePose = { position: new THREE.Vector3(), target: new THREE.Vector3() },
): ChasePose {
  const s = Number.isFinite(speed) ? speed : 0
  const abs = Math.min(Math.abs(s), 30)
  const fx = -Math.sin(yaw)
  const fz = -Math.cos(yaw)
  const back = 6.2 + abs * 0.12
  const height = 2.5 + abs * 0.035
  const look = 3.5 + abs * 0.1
  out.position.set(car.x - fx * back, height, car.z - fz * back)
  out.target.set(car.x + fx * look, 1.25, car.z + fz * look)
  return out
}

/** Engine pitch (Hz of the fundamental) and loudness for a speed, with a simple 5-speed gearbox. */
export function engineTone(speed: number, throttle: boolean, maxSpeed = 30): { frequency: number; gain: number; gear: number } {
  const abs = Math.min(Math.abs(Number.isFinite(speed) ? speed : 0), maxSpeed)
  const gears = 5
  const perGear = maxSpeed / gears
  const gear = Math.min(gears - 1, Math.floor(abs / perGear))
  const within = (abs - gear * perGear) / perGear
  const frequency = 38 + gear * 4 + within * 62
  const gain = abs < 0.05 && !throttle ? 0.018 : 0.03 + (throttle ? 0.035 : 0.01) + within * 0.012
  return { frequency, gain, gear: gear + 1 }
}

/** Subtle road-vibration camera shake in world units; zero when slow. */
export function shakeAmplitude(speed: number, maxSpeed = 30): number {
  const abs = Math.abs(Number.isFinite(speed) ? speed : 0)
  return Math.max(0, (abs - 12) / (maxSpeed - 12)) * 0.018
}
