import * as THREE from 'three'
import {
  dampFactor, firstPersonPose, followPose, fovForSpeed, photoPose, segmentHitT,
  type SegmentCollider,
} from './cameraRig'

/**
 * Camera controller (extracted from WorldCanvas in Pack 11): follow /
 * first-person / photo free-cam modes plus the cinematic poses for the
 * title/avatar/arrive/reveal screens. Owns smoothing state (look target,
 * bob phase, photo orbit) so WorldCanvas only wires input and calls
 * update() / updateCinematic() per frame.
 */

export type CameraMode = 'follow' | 'first' | 'photo'
export type ScreenMode = 'play' | 'title' | 'avatar' | 'arrive' | 'reveal' | 'fitting'

export interface PlayerPoseLike {
  position: { x: number; y: number; z: number }
  yaw: number
  pitch: number
  onGround: boolean
}

export interface CameraDeps {
  camera: THREE.PerspectiveCamera
  player: PlayerPoseLike
  colliders: () => SegmentCollider[]
  driving: () => boolean
  sittingSeat: () => { yaw: number } | null
  input: () => { forward: boolean; backward: boolean; left: boolean; right: boolean; sprint: boolean; jump: boolean; crouch: boolean }
  vehicleSpeed: () => number
  baseFov: () => number
  photoFov: () => number
  onModeChange?: (mode: CameraMode) => void
}

export class CameraController {
  mode: CameraMode = 'follow'
  private bobPhase = 0
  private photoYaw: number
  private photoPitch = 0.18
  private photoDist = 5
  private photoFocus = new THREE.Vector3()
  private smoothedLook = new THREE.Vector3()
  private camTmp = new THREE.Vector3()
  private cineTarget = new THREE.Vector3(0, 1.2, -10)
  private cinePos = new THREE.Vector3()
  private cineLook = new THREE.Vector3()

  constructor(private deps: CameraDeps) {
    this.photoYaw = deps.player.yaw
    this.photoFocus.set(deps.player.position.x, 1.3, deps.player.position.z)
    this.smoothedLook.set(deps.player.position.x, 1.25, deps.player.position.z)
  }

  get isPhoto(): boolean { return this.mode === 'photo' }
  get isFirst(): boolean { return this.mode === 'first' }

  setMode(next: CameraMode): void {
    if (this.mode === next) return
    this.mode = next
    if (next === 'photo') {
      const p = this.deps.player
      this.photoFocus.set(p.position.x, 1.3, p.position.z)
      this.photoYaw = p.yaw
      this.photoPitch = 0.18
    }
    this.deps.onModeChange?.(next)
  }

  togglePhoto(): void {
    this.setMode(this.mode === 'photo' ? 'follow' : 'photo')
  }

  toggleFirst(): void {
    if (this.deps.driving()) return
    this.setMode(this.mode === 'first' ? 'follow' : 'first')
  }

  /** Drag orbit while framing a photo. */
  orbitBy(dx: number, dy: number): void {
    if (!this.isPhoto) return
    this.photoYaw -= dx * 0.005
    this.photoPitch = Math.max(-1.2, Math.min(1.2, this.photoPitch + dy * 0.005))
  }

  /** Right-stick photo orbit (gamepad). */
  orbitByIntent(yawDelta: number, pitchDelta: number): void {
    if (!this.isPhoto) return
    this.photoYaw -= yawDelta
    this.photoPitch = Math.max(-1.2, Math.min(1.2, this.photoPitch - pitchDelta))
  }

  zoomBy(deltaY: number): void {
    if (!this.isPhoto) return
    this.photoDist = Math.max(1.5, Math.min(14, this.photoDist * (1 + deltaY * 0.001)))
  }

  /** WASD/Space/C pan of the photo focus point, clamped to the Lane bounds. */
  panBy(dt: number): void {
    if (!this.isPhoto) return
    const input = this.deps.input()
    const pan = (input.sprint ? 12 : 6) * dt
    const s = Math.sin(this.photoYaw)
    const c = Math.cos(this.photoYaw)
    const fwdAmt = (input.forward ? 1 : 0) - (input.backward ? 1 : 0)
    const rightAmt = (input.right ? 1 : 0) - (input.left ? 1 : 0)
    this.photoFocus.x = Math.max(-35, Math.min(35, this.photoFocus.x + (-s * fwdAmt + c * rightAmt) * pan))
    this.photoFocus.z = Math.max(-45, Math.min(35, this.photoFocus.z + (-c * fwdAmt - s * rightAmt) * pan))
    this.photoFocus.y = Math.max(0.2, Math.min(10, this.photoFocus.y + ((input.jump ? 1 : 0) - (input.crouch ? 1 : 0)) * 3 * dt))
  }

  /** Follow / first-person / photo pose for play mode (smoothed). */
  update(dt = 0.016, snap = false): void {
    const { camera, player } = this.deps
    const driving = this.deps.driving()
    const input = this.deps.input()
    const movingNow = !driving && (input.forward || input.backward || input.left || input.right)
    let pose
    let fovTarget: number
    if (this.mode === 'photo') {
      pose = photoPose(this.photoFocus, this.photoYaw, this.photoPitch, this.photoDist)
      const hitT = segmentHitT(this.photoFocus, pose.position, this.deps.colliders())
      if (hitT < 1) {
        const k = Math.max(0.12, hitT * 0.9)
        pose = {
          position: {
            x: this.photoFocus.x + (pose.position.x - this.photoFocus.x) * k,
            y: this.photoFocus.y + (pose.position.y - this.photoFocus.y) * k,
            z: this.photoFocus.z + (pose.position.z - this.photoFocus.z) * k,
          },
          look: pose.look,
        }
      }
      fovTarget = this.deps.photoFov()
    } else if (this.mode === 'first' && !driving) {
      if (movingNow && player.onGround) this.bobPhase += dt * (input.sprint ? 2.8 : 1.9)
      pose = firstPersonPose(
        { x: player.position.x, y: player.position.y, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
        this.bobPhase, movingNow,
      )
      fovTarget = this.deps.baseFov() + 10
    } else {
      const sitting = this.deps.sittingSeat()
      pose = followPose({
        player: { x: player.position.x, y: player.position.y, z: player.position.z, yaw: player.yaw, pitch: player.pitch },
        driving,
        sitting: Boolean(sitting),
        seatYaw: sitting?.yaw ?? player.yaw,
        colliders: this.deps.colliders(),
      })
      fovTarget = fovForSpeed(
        driving ? Math.abs(this.deps.vehicleSpeed()) : movingNow ? (input.sprint ? 7 : 4) : 0,
        driving, this.deps.baseFov(),
      )
    }
    const posK = snap ? 1 : dampFactor(dt, 14)
    camera.position.lerp(this.camTmp.set(pose.position.x, pose.position.y, pose.position.z), posK)
    this.smoothedLook.lerp(this.camTmp.set(pose.look.x, pose.look.y, pose.look.z), snap ? 1 : dampFactor(dt, 12))
    camera.lookAt(this.smoothedLook)
    const newFov = camera.fov + (fovTarget - camera.fov) * (snap ? 1 : dampFactor(dt, 4))
    if (Math.abs(newFov - camera.fov) > 0.01) {
      camera.fov = newFov
      camera.updateProjectionMatrix()
    }
  }

  /** Cinematic poses for title/avatar/arrive/reveal/fitting (damped glides). */
  updateCinematic(dt: number, mode: ScreenMode, elapsed: number): void {
    const { camera, player } = this.deps
    if (mode === 'fitting') {
      // In-world fitting room: a slow close orbit of the avatar on the trial
      // rug while the fitting drawer is open over the still-mounted world.
      const angle = elapsed * 0.35
      this.cinePos.set(
        player.position.x + Math.sin(angle) * 2.2,
        1.4,
        player.position.z + Math.cos(angle) * 2.2,
      )
      this.cineLook.set(player.position.x, 1.15, player.position.z)
    } else if (mode === 'avatar' || mode === 'reveal') {
      const reveal = mode === 'reveal'
      const angle = elapsed * (reveal ? 0.3 : 0.45)
      const radius = reveal ? 2.1 : 2.7
      this.cinePos.set(
        player.position.x + Math.sin(angle) * radius,
        reveal ? 1.45 : 1.55,
        player.position.z + Math.cos(angle) * radius,
      )
      this.cineLook.set(player.position.x, reveal ? 1.2 : 1.15, player.position.z)
    } else if (mode === 'arrive') {
      this.cinePos.set(2.2, 2.0, 4.2)
      this.cineLook.set(player.position.x, 1.2, player.position.z)
    } else {
      this.cinePos.set(3.0, 2.3, 0.6)
      this.cineLook.set(-0.8, 1.2, -17)
    }
    const k = Math.min(1, Math.max(0, dt) * 2.5)
    camera.position.lerp(this.cinePos, k)
    this.cineTarget.lerp(this.cineLook, k)
    camera.lookAt(this.cineTarget)
  }
}
