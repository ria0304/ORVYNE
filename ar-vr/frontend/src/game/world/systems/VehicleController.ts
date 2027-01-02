/**
 * Vehicle controller (extracted from WorldCanvas): the Lane car model +
 * driving state, park/toggle, autopilot cruising and crash-bump feedback.
 * Driving reuses the tested stepVehicle integrator; the avatar hides inside.
 */
import * as THREE from 'three'
import {
  createVehicleState, stepVehicle,
  type InputState, type PlayerState, type VehicleState,
} from '../../../lib/player'
import { createCarModel, type CarModel } from '../../../lib/vehicleModel'
import { cruiserAutopilotInput } from '../../../lib/cruiserAutopilot'
import type { WallCollider } from '../../../lib/collision'
import { nearestParking, pedestrianAhead } from '../../../lib/parkingZones'
import { CITY_BOUNDS } from '../destinations'

export interface VehicleSnapshot { driving: boolean; x: number; z: number; yaw: number }

/** Pure bump rule: was moving fast last frame, fully stopped now. */
export function vehicleCrashed(beforeSpeed: number, afterSpeed: number): boolean {
  return beforeSpeed > 7 && afterSpeed === 0
}

/** Server driver-session port (optional; local resume save works without it). */
export interface VehicleSessionPort {
  postSession(action: 'enter' | 'exit' | 'heartbeat' | 'release', snap: VehicleSnapshot): Promise<unknown>
}

export interface VehicleControllerDeps {
  onDrivingChange?: (driving: boolean) => void
  onVehicleChange?: (state: VehicleSnapshot) => void
  onBump?: () => void
  /** Show/hide the avatar rig (hidden while driving). */
  setAvatarVisible: (visible: boolean) => void
  resume?: { driving: boolean; x: number; z: number; yaw: number } | null
  vehiclePort?: VehicleSessionPort
}

export class VehicleController {
  readonly car: CarModel
  readonly vehicle: VehicleState
  driving = false
  autopilotOn = false
  carNear = false
  private readonly scratch = new THREE.Vector3()
  private parkX: number
  private parkZ: number
  private parkYaw = 0
  private lastBumpAt = -10
  private heartbeatClock = 0

  constructor(
    scene: THREE.Scene,
    parkedAt: THREE.Vector3,
    private readonly player: PlayerState,
    private readonly deps: VehicleControllerDeps,
  ) {
    this.car = createCarModel(0x7a2e3f)
    this.car.group.position.copy(parkedAt)
    scene.add(this.car.group)
    this.vehicle = createVehicleState()
    this.parkX = parkedAt.x
    this.parkZ = parkedAt.z
    const resume = deps.resume
    if (resume) this.applyResume(resume)
    this.reportVehicle()
  }

  private applyResume(resume: { driving: boolean; x: number; z: number; yaw: number }): void {
    if (![resume.x, resume.z, resume.yaw].every(Number.isFinite)) return
    this.parkX = resume.x
    this.parkZ = resume.z
    this.parkYaw = resume.yaw
    this.car.group.position.set(this.parkX, 0, this.parkZ)
    this.car.group.rotation.y = this.parkYaw
    if (resume.driving) {
      this.driving = true
      this.player.position.set(this.parkX, 0, this.parkZ)
      this.player.yaw = this.parkYaw
      this.player.pitch = 0
      this.deps.setAvatarVisible(false)
      this.deps.onDrivingChange?.(true)
    } else if (this.driving) {
      // The authoritative session says the cruiser is parked (another device
      // parked it, or the server swept a stale session): step out instead of
      // trusting the device-local resume save.
      this.driving = false
      this.autopilotOn = false
      this.vehicle.speed = 0
      this.deps.onDrivingChange?.(false)
      this.deps.setAvatarVisible(true)
    }
  }

  /** Server session wins over the device-local resume save when present. */
  hydrateFromServer(session: { parked?: boolean; position?: [number, number, number] | null; yaw?: number }): void {
    const pos = session.position
    if (!pos || pos.length !== 3 || !pos.every(Number.isFinite)) return
    this.applyResume({ driving: session.parked === false, x: pos[0], z: pos[2], yaw: session.yaw ?? 0 })
    this.reportVehicle()
  }

  private postSession(action: 'enter' | 'exit' | 'heartbeat' | 'release'): void {
    void this.deps.vehiclePort?.postSession(action, this.snapshot()).catch(() => undefined)
  }

  snapshot(): VehicleSnapshot {
    return {
      driving: this.driving,
      x: this.driving ? this.player.position.x : this.parkX,
      z: this.driving ? this.player.position.z : this.parkZ,
      yaw: this.driving ? this.player.yaw : this.parkYaw,
    }
  }

  reportVehicle(): void {
    this.deps.onVehicleChange?.(this.snapshot())
  }

  updateCarNear(): void {
    const d = this.driving ? 0 : Math.hypot(this.player.position.x - this.parkX, this.player.position.z - this.parkZ)
    this.carNear = !this.driving && d < 3.2
  }

  /** Park wherever the car stands and step out (shared by E and portal entry).
   *  Auto-park snaps an invalid stop into the nearest valid zone. */
  parkCar(): void {
    this.driving = false
    this.autopilotOn = false
    this.deps.onDrivingChange?.(false)
    this.vehicle.speed = 0
    const snapped = nearestParking(this.player.position.x, this.player.position.z)
    this.parkX = snapped.x
    this.parkZ = snapped.z
    this.player.position.x = snapped.x
    this.player.position.z = snapped.z
    this.parkYaw = this.player.yaw
    this.car.group.position.set(this.parkX, 0, this.parkZ)
    this.car.group.rotation.y = this.parkYaw
    this.player.position.x = this.parkX + Math.cos(this.parkYaw) * 1.9
    this.player.position.z = this.parkZ - Math.sin(this.parkYaw) * 1.9
    this.deps.setAvatarVisible(true)
    this.reportVehicle()
    this.postSession('exit')
  }

  toggle(clearSeat: () => void): void {
    if (this.driving) {
      this.parkCar()
    } else if (this.carNear) {
      clearSeat()
      this.driving = true
      this.deps.onDrivingChange?.(true)
      this.player.position.set(this.parkX, 0, this.parkZ)
      this.player.yaw = this.parkYaw
      this.player.pitch = 0
      this.deps.setAvatarVisible(false)
      this.postSession('enter')
    }
    this.reportVehicle()
  }

  toggleAutopilot(): void {
    this.autopilotOn = !this.autopilotOn
  }

  /** One driving frame: autopilot override, integrate, crash-bump throttling. */
  step(
    dt: number,
    input: InputState,
    colliders: readonly WallCollider[],
    waypoint: { x: number; z: number } | null,
    elapsed: number,
    pedestrians: readonly { x: number; z: number }[] = [],
  ): void {
    // Never drive into a pedestrian/NPC in the corridor ahead.
    if (pedestrians.length > 0 && this.vehicle.speed > 0.5 && pedestrianAhead(
      { x: this.player.position.x, z: this.player.position.z, yaw: this.player.yaw }, pedestrians, 4.5,
    )) {
      input.forward = false
    }
    if (this.autopilotOn && waypoint) {
      const auto = cruiserAutopilotInput(
        { x: this.player.position.x, z: this.player.position.z }, this.player.yaw, waypoint, this.vehicle.speed,
      )
      input.forward = auto.forward
      input.backward = auto.backward
      input.left = auto.left
      input.right = auto.right
      input.sprint = auto.sprint
    }
    const beforeSpeed = this.vehicle.speed
    stepVehicle(this.player, this.vehicle, input, dt, colliders, this.scratch, CITY_BOUNDS)
    // Server heartbeat + local resume refresh keep the parked/mid-drive
    // position identical across devices (5 s cadence while driving).
    this.heartbeatClock += dt
    if (this.heartbeatClock >= 5) {
      this.heartbeatClock = 0
      this.postSession('heartbeat')
      this.reportVehicle()
    }
    if (vehicleCrashed(beforeSpeed, this.vehicle.speed) && elapsed - this.lastBumpAt > 3.5) {
      this.lastBumpAt = elapsed
      this.deps.onBump?.()
    }
  }

  updateVisual(input: InputState, dt: number, isNight: boolean): void {
    if (!this.driving) return
    this.car.group.position.copy(this.player.position)
    this.car.group.rotation.y = this.player.yaw
    this.car.update({
      speed: this.vehicle.speed,
      steer: (input.left ? 1 : 0) - (input.right ? 1 : 0),
      braking: input.backward || input.crouch,
      night: isNight ? 1 : 0,
      dt,
    })
  }

  dispose(): void {
    this.postSession('release')
    this.car.dispose()
  }
}
