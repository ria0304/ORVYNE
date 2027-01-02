/**
 * Player controller (extracted from WorldCanvas): owns the player state,
 * avatar rig, sitting/seat logic, on-foot stepping (incl. bump feedback),
 * footstep dust/sound hooks, emote playback and companion snapping.
 * Vehicle movement lives in VehicleController; camera in CameraController.
 */
import * as THREE from 'three'
import {
  applyLook, createPlayer, stepPlayer,
  type InputState, type PlayerState,
} from '../../../lib/player'
import { createAvatar, type AvatarEmote, type AvatarOutfitPiece, type AvatarPresence } from '../../../lib/avatar'
import { garmentKind } from '../../../lib/garment'
import { surfaceAt, type FootstepSurface } from '../footsteps'
import { lookAngles } from '../characterLife'
import { addToStateHistory, type AvatarAnimState } from '../../../game/avatar/animationState'
import type { AvatarProps } from '../../avatar/types'
import type { Look } from '../../state/types'
import type { SeatSpot } from '../scene'
import type { AmbientFx } from '../ambientFx'

export function outfitPieces(look: Look | null): AvatarOutfitPiece[] {
  if (!look) return []
  return look.items.map(item => ({
    kind: garmentKind(item.category),
    slot: item.slot,
    color: item.color,
    name: item.name,
    fabric: item.fabric,
    easeMetres: item.ease,
    image_url: item.image_url,
    asset_url: item.asset_url,
  }))
}

export interface PlayerControllerDeps {
  spawn: THREE.Vector3
  avatar: AvatarProps
  look: Look | null
  seats: readonly SeatSpot[]
  resumePitch?: number | null
  resumeSeat?: { x: number; z: number } | null
  resumeInVenue?: boolean
  onSeatChange?: (seat: { x: number; z: number; label: string } | null) => void
  onBump?: () => void
}

export interface PoseContext {
  dt: number
  elapsed: number
  mode: string
  titleSpot: THREE.Vector3
  driving: boolean
  firstPerson: boolean
  sitting: SeatSpot | null
  moving: boolean
  sprint: boolean
  wind: number
  /** Nearest neighbour to glance at, or null. */
  glance: { x: number; z: number } | null
}

const EMOTE_DURATIONS: Record<string, number> = { wave: 1.4, twirl: 0.9, pose: 1.8, dance: 4 }

export class PlayerController {
  readonly player: PlayerState
  readonly avatar: AvatarPresence
  sittingSeat: SeatSpot | null = null
  seatNear: SeatSpot | null = null
  private activeEmote: AvatarEmote = 'none'
  private emoteUntil = -1
  private bumpTime = 0
  private lastBumpAt = -10
  private prevPlayerYaw: number
  private prevFootX: number
  private prevFootZ: number
  private stepAcc = 0
  private turnAccum = 0
  private currentAnimState: AvatarAnimState = 'idle'

  constructor(scene: THREE.Scene, private readonly deps: PlayerControllerDeps) {
    this.player = createPlayer(deps.spawn)
    if (Number.isFinite(deps.resumePitch)) {
      this.player.pitch = Math.max(-1.2, Math.min(1.2, deps.resumePitch as number))
    }
    this.prevPlayerYaw = this.player.yaw
    this.prevFootX = this.player.position.x
    this.prevFootZ = this.player.position.z
    this.avatar = createAvatar(deps.avatar, outfitPieces(deps.look))
    scene.add(this.avatar.mesh)
    // Resume sitting on the nearest seat to where the player left off.
    // (Inside a streamed venue the streaming resume owns the spot.)
    if (!deps.resumeInVenue && deps.resumeSeat
      && Number.isFinite(deps.resumeSeat.x) && Number.isFinite(deps.resumeSeat.z)) {
      let bestSeat: SeatSpot | null = null
      let bestSeatDistance = 1.6
      for (const seat of deps.seats) {
        const distance = Math.hypot(seat.x - deps.resumeSeat.x, seat.z - deps.resumeSeat.z)
        if (distance < bestSeatDistance) { bestSeat = seat; bestSeatDistance = distance }
      }
      if (bestSeat) this.sitDown(bestSeat)
    }
    this.reportSeat()
  }

  get presence(): AvatarPresence { return this.avatar }

  applyLook(dx: number, dy: number, sensitivity: number): void {
    applyLook(this.player, dx, dy, sensitivity)
  }

  resetLook(): void {
    this.player.yaw = 0
    this.player.pitch = 0
  }

  sitDown(seat: SeatSpot): void {
    this.sittingSeat = seat
    this.player.position.set(seat.x, 0, seat.z)
    this.player.yaw = seat.yaw
    this.player.pitch = 0
  }

  standUp(): void {
    if (!this.sittingSeat) return
    const seat = this.sittingSeat
    this.sittingSeat = null
    this.player.position.x = seat.x - Math.sin(seat.yaw) * 0.65
    this.player.position.z = seat.z - Math.cos(seat.yaw) * 0.65
    this.player.yaw = seat.yaw
  }

  clearSeat(): void {
    this.sittingSeat = null
    this.reportSeat()
  }

  reportSeat(): void {
    this.deps.onSeatChange?.(
      this.sittingSeat ? { x: this.sittingSeat.x, z: this.sittingSeat.z, label: this.sittingSeat.label } : null,
    )
  }

  toggleSeat(): void {
    if (this.sittingSeat) this.standUp()
    else if (this.seatNear) this.sitDown(this.seatNear)
    this.reportSeat()
  }

  nearestSeat(venueSeats: readonly SeatSpot[] = []): SeatSpot | null {
    const player = this.player
    let best: SeatSpot | null = null
    let bestDist = 2.3
    for (const seat of this.deps.seats) {
      const d = Math.hypot(player.position.x - seat.x, player.position.z - seat.z)
      if (d < bestDist) { best = seat; bestDist = d }
    }
    for (const seat of venueSeats) {
      const d = Math.hypot(player.position.x - seat.x, player.position.z - seat.z)
      if (d < bestDist) { best = seat; bestDist = d }
    }
    return best
  }

  /** Snap Luna + pet companions into formation beside the player. */
  snapFollowers(lunaGroup: THREE.Object3D, petGroup: THREE.Object3D): void {
    const player = this.player
    const up = new THREE.Vector3(0, 1, 0)
    const lunaOffset = new THREE.Vector3(0.95, 1.45, -0.25).applyAxisAngle(up, player.yaw)
    lunaGroup.position.set(player.position.x + lunaOffset.x, lunaOffset.y, player.position.z + lunaOffset.z)
    const petOffset = new THREE.Vector3(-0.85, 0, 0.55).applyAxisAngle(up, player.yaw)
    petGroup.position.set(player.position.x + petOffset.x, 0, player.position.z + petOffset.z)
  }

  teleport(x: number, z: number, yaw: number): void {
    this.player.position.set(x, 0, z)
    this.player.yaw = yaw
    this.player.pitch = 0
    this.prevFootX = x
    this.prevFootZ = z
  }

  /** On-foot stepping with bump detection. Returns true when the player moved. */
  stepOnFoot(
    input: InputState,
    dt: number,
    opts: {
      elapsed: number
      colliders: Parameters<typeof stepPlayer>[4]
      bounds: { minX: number; maxX: number; minZ: number; maxZ: number }
      groundHeight?: (x: number, z: number, y: number) => number
      wantsMove: boolean
    },
  ): void {
    const beforeX = this.player.position.x
    const beforeZ = this.player.position.z
    const totalDt = Math.max(0, dt)
    const steps = Math.max(1, Math.ceil(totalDt / 0.05))
    const stepDt = totalDt > 0 ? totalDt / steps : 0
    for (let i = 0; i < steps; i++) {
      stepPlayer(this.player, input, stepDt, {
        canJump: true, canSprint: true, canCrouch: true, bounds: opts.bounds,
        groundHeight: opts.groundHeight,
      }, opts.colliders)
    }
    if (opts.wantsMove) {
      const moved = Math.hypot(this.player.position.x - beforeX, this.player.position.z - beforeZ)
      const expected = (input.sprint ? 7 : 4) * totalDt
      if (moved < expected * 0.3) this.bumpTime += totalDt
      else this.bumpTime = Math.max(0, this.bumpTime - totalDt * 2)
      if (this.bumpTime > 0.22 && opts.elapsed - this.lastBumpAt > 3.5) {
        this.lastBumpAt = opts.elapsed
        this.bumpTime = 0
        this.deps.onBump?.()
      }
    } else {
      this.bumpTime = 0
    }
  }

  triggerEmote(emote: Exclude<AvatarEmote, 'none'>, elapsed: number, onSpin?: () => void): void {
    this.activeEmote = emote
    this.emoteUntil = elapsed + (EMOTE_DURATIONS[emote] ?? 1)
    if (emote === 'twirl' || emote === 'dance') onSpin?.()
  }

  currentEmote(elapsed: number): AvatarEmote {
    return elapsed < this.emoteUntil ? this.activeEmote : 'none'
  }

  /** Position/rotate the avatar rig and advance its animation for this frame. */
  pose(ctx: PoseContext): void {
    const mesh = this.avatar.mesh
    const player = this.player
    if (ctx.mode === 'title') mesh.position.copy(ctx.titleSpot)
    else mesh.position.copy(player.position)
    if (ctx.sitting) mesh.position.y = ctx.sitting.surfaceY - 0.52
    if (!ctx.driving) mesh.visible = !ctx.firstPerson
    mesh.rotation.y = ctx.mode === 'avatar' || ctx.mode === 'fitting' ? ctx.elapsed * 0.55
      : ctx.mode === 'title' ? ctx.elapsed * 0.3 + Math.PI : player.yaw + Math.PI
    // Glance at the nearest neighbour when one is close.
    let lookYaw = 0
    let lookPitch = 0
    if (!ctx.driving && ctx.glance) {
      const angles = lookAngles(mesh.rotation.y, player.position.x, player.position.z, 1.5, ctx.glance.x, ctx.glance.z, 1.5)
      lookYaw = angles.yaw
      lookPitch = angles.pitch
    }
    // Live turn rate for the cloth solver: yaw rate in play, turntable rates otherwise.
    let yawDelta = player.yaw - this.prevPlayerYaw
    while (yawDelta > Math.PI) yawDelta -= Math.PI * 2
    while (yawDelta < -Math.PI) yawDelta += Math.PI * 2
    this.prevPlayerYaw = player.yaw
    // Smooth turn accumulation for natural animation blending.
    this.turnAccum = this.turnAccum * 0.85 + yawDelta * 0.15
    const turnRate = ctx.mode === 'avatar' || ctx.mode === 'fitting'
      ? this.turnAccum
      : ctx.mode === 'title'
        ? 0.3
        : ctx.dt > 0 ? this.turnAccum / ctx.dt : 0
    // Determine current animation state from motion input for blending history
    const moving = ctx.moving || (ctx.sprint ? 7 : 4) > 0.05
    let newState: AvatarAnimState
    const emote = this.currentEmote(ctx.elapsed)
    if (ctx.driving) newState = 'driver'
    else if (emote !== 'none') newState = 'emote'
    else if (ctx.sitting) newState = 'sit'
    else if (moving) newState = (ctx.sprint ? 7 : 4) >= 5.5 ? 'run' : 'walk'
    else newState = 'idle'
    // Only add to history if state changed
    if (newState !== this.currentAnimState) {
      this.currentAnimState = newState
      const now = ctx.elapsed
      addToStateHistory(newState, now)
    }
    this.avatar.animate(ctx.dt, {
      moving: ctx.moving, speed: ctx.sprint ? 7 : 4, onGround: player.onGround,
      crouching: player.crouching && !ctx.driving, sitting: Boolean(ctx.sitting),
      drivePose: ctx.driving ? 'driver' : false,
      lookYaw, lookPitch,
      emote: this.currentEmote(ctx.elapsed),
      wind: ctx.wind,
      turnRate,
    })
  }

  /** Footstep dust + sound hook, every ~0.75 m of travel on foot. */
  updateFootsteps(moving: boolean, driving: boolean, ambientFx: AmbientFx, onFootstep?: (surface: FootstepSurface) => void): void {
    const frameMoved = Math.hypot(this.player.position.x - this.prevFootX, this.player.position.z - this.prevFootZ)
    this.prevFootX = this.player.position.x
    this.prevFootZ = this.player.position.z
    if (moving && this.player.onGround && !driving) {
      this.stepAcc += frameMoved
      if (this.stepAcc >= 0.75) {
        this.stepAcc = 0
        const surface = surfaceAt(this.player.position.x, this.player.position.z)
        ambientFx.spawnDust(this.player.position.x, this.player.position.z, surface)
        onFootstep?.(surface)
      }
    } else {
      this.stepAcc = 0
    }
  }

  setAppearance(avatar: AvatarProps, look: Look | null): void {
    this.avatar.setAppearance(avatar, outfitPieces(look))
  }

  dispose(): void {
    this.avatar.dispose()
  }
}
