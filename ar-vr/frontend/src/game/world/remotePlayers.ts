import * as THREE from 'three'
import { createAvatar, type AvatarEmote, type AvatarPresence } from '../../lib/avatar'
import { createCarModel, type CarModel } from '../../lib/vehicleModel'
import type { PresenceEmote, PresencePlayer } from '../../lib/presence'
import { buildLuna, type LunaPresence } from './scene'
import { buildPetMesh } from './props'
import { clearGroup } from './entities'
import { lodFor } from './lod'
import type { EffectiveTier } from './quality'

/**
 * Remote visitor avatars for the game shell (Priority 4, extracted from
 * WorldCanvas for the P7 split). The gateway presence socket delivers
 * normalised PresencePlayer snapshots (lib/presence); this layer owns one
 * parametric rig per remote user, eases rigs toward their reported
 * positions, plays their walk cycle while they travel, and performs the
 * emotes they send. Pure sceneGraph work — React only feeds snapshots in.
 */

const EMOTE_DURATIONS: Record<string, number> = { wave: 1.4, twirl: 0.9, pose: 1.8, dance: 4 }

/** Beyond this reported-vs-rendered gap a rig snaps instead of easing. */
export const TELEPORT_SNAP_M = 10

export function teleportSnapThreshold(tier: EffectiveTier): number {
  if (tier === 'high') return 15
  if (tier === 'low') return 6
  return 10
}

// Scratch vectors reused every frame: the update loop runs for every rig on
// every frame and must not allocate.
const PET_OFFSET = new THREE.Vector3(-0.85, 0, 0.55)
const UP_AXIS = new THREE.Vector3(0, 1, 0)
const PET_SCRATCH = new THREE.Vector3()

/** Map a wire emote onto a rig emote the parametric avatar can perform. */
export function presenceEmoteToAvatar(emote: PresenceEmote | string): Exclude<AvatarEmote, 'none'> {
  switch (emote) {
    case 'dance': return 'dance'
    case 'bow': return 'pose'
    case 'clap': return 'pose'
    case 'cheer': return 'wave'
    case 'laugh': return 'twirl'
    case 'wave':
    default: return 'wave'
  }
}

/** Map a game-shell emote (HUD wheel) onto the wire presence vocabulary. */
export function gameEmoteToPresence(emote: 'wave' | 'twirl' | 'pose' | 'dance'): PresenceEmote {
  switch (emote) {
    case 'dance': return 'dance'
    case 'twirl': return 'cheer'
    case 'pose': return 'bow'
    default: return 'wave'
  }
}

interface RemoteRig {
  presence: AvatarPresence
  /** Interpolated render position (the reported position is the target). */
  position: THREE.Vector3
  target: THREE.Vector3
  yaw: number
  targetYaw: number
  emote: Exclude<AvatarEmote, 'none'>
  emoteUntil: number
  /** Last emote nonce applied (from the React-side emote map). */
  emoteNonce: number
  /** Avatar/outfit signature last drawn, to avoid rebuilds on every tick. */
  appearanceKey: string
  /** The owner's Luna as this peer publishes it (colours/accessory/mode). */
  luna: LunaPresence | null
  lunaKey: string
  /** First published pet, following at the rig's left shoulder. */
  pet: THREE.Group | null
  petKey: string
  /** Owner's cruiser while driving (shared vehicle presence). */
  car: CarModel | null
  carTarget: THREE.Vector3
  carYaw: number
  carTargetYaw: number
}

const appearanceKeyOf = (player: PresencePlayer): string =>
  JSON.stringify([player.avatar.type, player.avatar.primary, player.avatar.secondary,
    player.avatar.modelSpec ?? null, player.avatar.outfit ?? []])

const companionKeyOf = (player: PresencePlayer): string =>
  player.companion
    ? JSON.stringify([player.companion.mode, player.companion.accessory,
      player.companion.shellColor ?? null, player.companion.eyeColor ?? null, player.companion.accentColor ?? null])
    : 'none'

const petKeyOf = (player: PresencePlayer): string => {
  const pet = player.pets?.[0]
  return pet ? JSON.stringify([pet.species, pet.name, pet.coatColor, pet.accessory]) : 'none'
}

export class RemotePlayerLayer {
  readonly group = new THREE.Group()
  private rigs = new Map<string, RemoteRig>()

  constructor() {
    this.group.name = 'remote-players'
  }

  /** (Re)build a rig's Luna + first pet from its latest presence payload. */
  private attachCompanions(rig: RemoteRig, player: PresencePlayer): void {
    const lunaKey = companionKeyOf(player)
    if (lunaKey !== rig.lunaKey) {
      rig.lunaKey = lunaKey
      if (rig.luna) {
        this.group.remove(rig.luna.group)
        clearGroup(rig.luna.group)
        rig.luna = null
      }
      const companion = player.companion
      if (companion && companion.mode !== 'docked') {
        rig.luna = buildLuna({
          shellColor: companion.shellColor,
          eyeColor: companion.eyeColor,
          accentColor: companion.accentColor,
          accessory: companion.accessory,
        })
        rig.luna.group.scale.setScalar(0.62)
        rig.luna.group.name = `remote-luna:${player.userId}`
        this.group.add(rig.luna.group)
      }
    }
    const petKey = petKeyOf(player)
    if (petKey !== rig.petKey) {
      rig.petKey = petKey
      if (rig.pet) {
        this.group.remove(rig.pet)
        // Pet meshes reuse shared unit geometry and cached materials, so only
        // detach the children; disposing them would break every other pet.
        rig.pet.clear()
        rig.pet = null
      }
      const pet = player.pets?.[0]
      if (pet) {
        rig.pet = buildPetMesh(pet.species, pet.coatColor, pet.accessory)
        rig.pet.traverse(obj => {
          const mesh = obj as THREE.Mesh
          if (mesh.isMesh) mesh.castShadow = false
        })
        rig.pet.name = `remote-pet:${player.userId}`
        this.group.add(rig.pet)
      }
    }
  }

  /** Create/remove the owner's cruiser rig from its latest vehicle pose. */
  private attachVehicle(rig: RemoteRig, player: PresencePlayer): void {
    const vehicle = player.vehicle
    if (vehicle?.driving) {
      rig.carTarget.set(vehicle.x, 0, vehicle.z)
      rig.carTargetYaw = vehicle.yaw
      if (!rig.car) {
        rig.car = createCarModel(player.avatar.primary)
        rig.car.group.name = `remote-car:${player.userId}`
        rig.car.group.position.copy(rig.carTarget)
        rig.car.group.rotation.y = vehicle.yaw
        rig.carYaw = vehicle.yaw
        this.group.add(rig.car.group)
      }
    } else if (rig.car) {
      this.group.remove(rig.car.group)
      rig.car.dispose()
      rig.car = null
    }
  }

  private disposeRig(rig: RemoteRig): void {
    this.group.remove(rig.presence.mesh)
    rig.presence.dispose()
    if (rig.car) {
      this.group.remove(rig.car.group)
      rig.car.dispose()
      rig.car = null
    }
    if (rig.luna) {
      this.group.remove(rig.luna.group)
      clearGroup(rig.luna.group)
      rig.luna = null
    }
    if (rig.pet) {
      this.group.remove(rig.pet)
      // Shared unit geometry + cached materials: detach, never dispose.
      rig.pet.clear()
      rig.pet = null
    }
  }

  /** Create/remove rigs to match the latest presence snapshot list. */
  sync(players: PresencePlayer[]): void {
    const seen = new Set<string>()
    for (const player of players) {
      seen.add(player.userId)
      const rig = this.rigs.get(player.userId)
      const target = new THREE.Vector3(player.position.x, player.position.y, player.position.z)
      if (!rig) {
        const presence = createAvatar(
          {
            type: player.avatar.type,
            primary: player.avatar.primary,
            secondary: player.avatar.secondary,
            modelSpec: player.avatar.modelSpec ?? undefined,
          },
          player.avatar.outfit ?? [],
        )
        presence.mesh.position.copy(target)
        this.group.add(presence.mesh)
        const fresh: RemoteRig = {
          presence,
          position: target.clone(),
          target,
          yaw: player.yaw,
          targetYaw: player.yaw,
          emote: 'wave',
          emoteUntil: -1,
          emoteNonce: 0,
          appearanceKey: appearanceKeyOf(player),
          luna: null,
          lunaKey: 'unset',
          pet: null,
          petKey: 'unset',
          car: null,
          carTarget: target.clone(),
          carYaw: player.yaw,
          carTargetYaw: player.yaw,
        }
        this.rigs.set(player.userId, fresh)
        this.attachCompanions(fresh, player)
        this.attachVehicle(fresh, player)
      } else {
        this.attachCompanions(rig, player)
        this.attachVehicle(rig, player)
        rig.target.copy(target)
        rig.targetYaw = player.yaw
        // Re-draw only if their worn outfit actually changed.
        const key = appearanceKeyOf(player)
        if (key !== rig.appearanceKey) {
          rig.appearanceKey = key
          rig.presence.setAppearance(
            {
              type: player.avatar.type,
              primary: player.avatar.primary,
              secondary: player.avatar.secondary,
              modelSpec: player.avatar.modelSpec ?? undefined,
            },
            player.avatar.outfit ?? [],
          )
        }
      }
    }
    for (const [userId, rig] of this.rigs) {
      if (seen.has(userId)) continue
      this.disposeRig(rig)
      this.rigs.delete(userId)
    }
  }

  /** Perform a wire emote on one remote rig for its natural duration. */
  triggerEmote(userId: string, emote: PresenceEmote | string, elapsed: number): void {
    const rig = this.rigs.get(userId)
    if (!rig) return
    const avatarEmote = presenceEmoteToAvatar(emote)
    rig.emote = avatarEmote
    rig.emoteUntil = elapsed + (EMOTE_DURATIONS[avatarEmote] ?? 1.4)
  }

  /**
   * Ease every rig toward its reported target and animate it. `emotes` is
   * the React-side map of remote emote events keyed by user id; each
   * nonce fires once.
   */
  update(
    dt: number,
    elapsed: number,
    emotes: Record<string, { emote: string; nonce: number }> = {},
    viewer?: { x: number; z: number },
    tier: EffectiveTier = 'medium',
  ): void {
    const step = Math.max(0, Math.min(dt, 0.1))
    const snapThreshold = teleportSnapThreshold(tier)
    for (const [userId, rig] of this.rigs) {
      const event = emotes[userId]
      if (event && event.nonce !== rig.emoteNonce && event.nonce > 0) {
        rig.emoteNonce = event.nonce
        this.triggerEmote(userId, event.emote, elapsed)
      }
      const beforeX = rig.position.x
      const beforeZ = rig.position.z
      // Teleport/portal/reconnect snap (R3 multiplayer): a rig reported far
      // from where it renders must reappear there, not slide across the
      // world through walls. Ordinary walking stays smoothly eased.
      const targetDistance = Math.hypot(rig.target.x - rig.position.x, rig.target.z - rig.position.z)
      if (targetDistance > snapThreshold) {
        rig.position.copy(rig.target)
        rig.yaw = rig.targetYaw
      }
      const ease = Math.min(1, step * 8)
      rig.position.lerp(rig.target, ease)
      const moved = Math.hypot(rig.position.x - beforeX, rig.position.z - beforeZ)
      rig.presence.mesh.position.copy(rig.position)
      // Shortest-arc yaw easing so rigs swing through turns like the player.
      let diff = rig.targetYaw - rig.yaw
      if (diff > Math.PI) diff -= Math.PI * 2
      else if (diff < -Math.PI) diff += Math.PI * 2
      const yawEase = step * (tier === 'high' ? 12 : tier === 'low' ? 6 : 10)
      rig.yaw += diff * Math.min(1, yawEase)
      rig.presence.mesh.rotation.y = rig.yaw + Math.PI
      // Shared cruiser: ease the car to the owner's reported pose; the
      // remote avatar rides inside (hidden) while driving.
      if (rig.car) {
        const carDistance = rig.car.group.position.distanceTo(rig.carTarget)
        if (carDistance > TELEPORT_SNAP_M) rig.car.group.position.copy(rig.carTarget)
        else rig.car.group.position.lerp(rig.carTarget, ease)
        let carDiff = rig.carTargetYaw - rig.carYaw
        while (carDiff > Math.PI) carDiff -= Math.PI * 2
        while (carDiff < -Math.PI) carDiff += Math.PI * 2
        rig.carYaw += carDiff * Math.min(1, step * 10)
        rig.car.group.rotation.y = rig.carYaw
      }
      // LOD: far visitors keep interpolating but stop paying the rig
      // animation cost (and hide entirely past the budget).
      const distance = viewer
        ? Math.hypot(viewer.x - rig.position.x, viewer.z - rig.position.z)
        : 0
      const level = lodFor(distance, tier)
      rig.presence.mesh.visible = level !== 'culled' && !rig.car
      if (rig.car) rig.car.group.visible = level !== 'culled'
      if (rig.luna) rig.luna.group.visible = level !== 'culled'
      if (rig.pet) rig.pet.visible = level !== 'culled'
      if (level === 'culled') continue
      // Their Luna follows the same shoulder offset as the local player's,
      // so a peer's companion crosses doors with them in every scope.
      if (rig.luna) rig.luna.animate(step, rig.position, elapsed, rig.yaw)
      if (rig.pet) {
        const offset = PET_SCRATCH.copy(PET_OFFSET).applyAxisAngle(UP_AXIS, rig.yaw)
        const bob = moved > 0.002 ? Math.abs(Math.sin(elapsed * 9)) * 0.05 : Math.sin(elapsed * 2) * 0.012
        rig.pet.position.set(rig.position.x + offset.x, bob, rig.position.z + offset.z)
        rig.pet.rotation.y = Math.atan2(rig.position.x - rig.pet.position.x, rig.position.z - rig.pet.position.z)
      }
      rig.presence.animate(step, {
        moving: moved > 0.002,
        speed: 4,
        onGround: true,
        emote: elapsed < rig.emoteUntil ? rig.emote : 'none',
        // Remote visitors are background actors: skip per-vertex cloth.
        cloth: false,
      })
    }
  }

  /** Render positions (for tests/debug). */
  positions(): { userId: string; x: number; z: number }[] {
    return [...this.rigs.entries()].map(([userId, rig]) => ({
      userId, x: rig.position.x, z: rig.position.z,
    }))
  }

  get size(): number {
    return this.rigs.size
  }

  dispose(): void {
    for (const rig of this.rigs.values()) this.disposeRig(rig)
    this.rigs.clear()
  }
}
