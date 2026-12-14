import * as THREE from 'three'
import { createCarModel, type CarModel } from '../../lib/vehicleModel'

/**
 * Ambient Lane traffic (Priority 5): two delivery cars loop the street on
 * a simple waypoint circuit (north up the east lane, back south down the
 * west lane) and brake politely when the player steps out in front of
 * them. The stepping logic is pure and unit-tested; the layer below only
 * draws it with the same car model the player drives.
 */

export interface TrafficPoint { x: number; z: number }

export interface TrafficCarState {
  x: number
  z: number
  /** Player-convention yaw: forward is (-sin yaw, -cos yaw). */
  yaw: number
  speed: number
  waypointIndex: number
  color: number
}

/** One rectangular loop of the Lane: east lane north, west lane south. */
export const TRAFFIC_LOOP: TrafficPoint[] = [
  { x: 2.2, z: 6 },
  { x: 2.2, z: -23 },
  { x: -2.2, z: -23 },
  { x: -2.2, z: 6 },
]

export const TRAFFIC_CRUISE_MS = 4.2
const WAYPOINT_REACHED_M = 1.1
const BRAKE_AHEAD_M = 4.2
const BRAKE_NEAR_M = 2.4

export function createTrafficCar(waypointIndex: number, color: number): TrafficCarState {
  const start = TRAFFIC_LOOP[waypointIndex % TRAFFIC_LOOP.length]
  const next = TRAFFIC_LOOP[(waypointIndex + 1) % TRAFFIC_LOOP.length]
  return {
    x: start.x, z: start.z,
    yaw: Math.atan2(-(next.x - start.x), -(next.z - start.z)),
    speed: TRAFFIC_CRUISE_MS,
    waypointIndex: (waypointIndex + 1) % TRAFFIC_LOOP.length,
    color,
  }
}

/** Advance one ambient car; `player` brakes it when stepped in front. */
export function stepTrafficCar(
  car: TrafficCarState,
  dt: number,
  player: TrafficPoint | null,
): TrafficCarState {
  const step = Math.max(0, Math.min(dt, 0.1))
  const target = TRAFFIC_LOOP[car.waypointIndex]
  const dx = target.x - car.x
  const dz = target.z - car.z
  const distance = Math.hypot(dx, dz)

  // Advance the circuit when we reach the current waypoint.
  let waypointIndex = car.waypointIndex
  if (distance < WAYPOINT_REACHED_M) {
    waypointIndex = (waypointIndex + 1) % TRAFFIC_LOOP.length
  }
  const nextTarget = TRAFFIC_LOOP[waypointIndex]
  const ndx = nextTarget.x - car.x
  const ndz = nextTarget.z - car.z
  const headingYaw = Math.atan2(-ndx, -ndz)

  // Brake for the player: hard ahead in the driving cone, gentle when a
  // pedestrian is simply close beside the lane. Never brake for someone
  // behind the car — traffic keeps flowing past parked moments.
  let desiredSpeed = TRAFFIC_CRUISE_MS
  if (player && step > 0) {
    const px = player.x - car.x
    const pz = player.z - car.z
    const playerDistance = Math.hypot(px, pz)
    const forwardX = -Math.sin(car.yaw)
    const forwardZ = -Math.cos(car.yaw)
    const ahead = playerDistance > 0.01
      ? (px * forwardX + pz * forwardZ) / playerDistance
      : 0
    if (playerDistance < BRAKE_NEAR_M) desiredSpeed = 0
    else if (playerDistance < BRAKE_AHEAD_M && ahead > 0.35) desiredSpeed = 0
  }

  const accel = desiredSpeed > car.speed ? 2.2 : 6.5
  const speed = car.speed + Math.max(-accel * step, Math.min(accel * step, desiredSpeed - car.speed))
  const move = speed * step
  const travel = Math.min(move, Math.max(0, distance))
  const ux = distance > 0.01 ? dx / distance : 0
  const uz = distance > 0.01 ? dz / distance : 0

  // Shortest-arc yaw easing into the new heading.
  let yawDiff = headingYaw - car.yaw
  while (yawDiff > Math.PI) yawDiff -= Math.PI * 2
  while (yawDiff < -Math.PI) yawDiff += Math.PI * 2
  const yaw = car.yaw + yawDiff * Math.min(1, step * 5)

  return {
    ...car,
    x: car.x + ux * travel,
    z: car.z + uz * travel,
    yaw,
    speed: Math.max(0, speed),
    waypointIndex,
  }
}

/** THREE layer: two loop cars drawn with the player's car model. */
export class AmbientTrafficLayer {
  readonly group = new THREE.Group()
  private cars: { state: TrafficCarState; model: CarModel; parts: THREE.Mesh[]; casting: boolean }[] = []

  constructor() {
    this.group.name = 'ambient-traffic'
    for (const [index, color] of [[0, 0x33524f], [2, 0x7a4a2b]] as const) {
      const state = createTrafficCar(index, color)
      const model = createCarModel(color)
      model.group.position.set(state.x, 0, state.z)
      model.group.rotation.y = state.yaw
      this.group.add(model.group)
      const parts: THREE.Mesh[] = []
      model.group.traverse(obj => { if ((obj as THREE.Mesh).isMesh) parts.push(obj as THREE.Mesh) })
      this.cars.push({ state, model, parts, casting: true })
    }
  }

  update(dt: number, player: TrafficPoint, isNight: boolean): void {
    for (const entry of this.cars) {
      const before = entry.state.speed
      entry.state = stepTrafficCar(entry.state, dt, player)
      // R2 A2: distant traffic does not pay into the shadow pass.
      const wantCast = Math.hypot(player.x - entry.state.x, player.z - entry.state.z) <= 22
      if (wantCast !== entry.casting) {
        entry.casting = wantCast
        for (const part of entry.parts) part.castShadow = wantCast
      }
      entry.model.group.position.set(entry.state.x, 0, entry.state.z)
      entry.model.group.rotation.y = entry.state.yaw
      entry.model.update({
        speed: entry.state.speed,
        steer: 0,
        braking: entry.state.speed < before - 0.01,
        night: isNight ? 1 : 0,
        dt: Math.max(0, Math.min(dt, 0.1)),
      })
    }
  }

  /** Snapshot of car states (tests/debug). */
  states(): TrafficCarState[] {
    return this.cars.map(entry => ({ ...entry.state }))
  }

  dispose(): void {
    for (const entry of this.cars) {
      this.group.remove(entry.model.group)
      entry.model.dispose()
    }
    this.cars = []
  }
}
