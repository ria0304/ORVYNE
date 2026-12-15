import * as THREE from 'three'
import { createAvatar, type AvatarEmote, type AvatarPresence } from '../../lib/avatar'
import type { PresenceEmote, PresencePlayer } from '../../lib/presence'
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
export const TELEPORT_SNAP_M = 12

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
}

const appearanceKeyOf = (player: PresencePlayer): string =>
  JSON.stringify([player.avatar.type, player.avatar.primary, player.avatar.secondary,
    player.avatar.modelSpec ?? null, player.avatar.outfit ?? []])

export class RemotePlayerLayer {
  readonly group = new THREE.Group()
  private rigs = new Map<string, RemoteRig>()

  constructor() {
    this.group.name = 'remote-players'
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
        this.rigs.set(player.userId, {
          presence,
          position: target.clone(),
          target,
          yaw: player.yaw,
          targetYaw: player.yaw,
          emote: 'wave',
          emoteUntil: -1,
          emoteNonce: 0,
          appearanceKey: appearanceKeyOf(player),
        })
      } else {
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
      this.group.remove(rig.presence.mesh)
      rig.presence.dispose()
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
      if (targetDistance > TELEPORT_SNAP_M) {
        rig.position.copy(rig.target)
        rig.yaw = rig.targetYaw
      }
      const ease = Math.min(1, step * 8)
      rig.position.lerp(rig.target, ease)
      const moved = Math.hypot(rig.position.x - beforeX, rig.position.z - beforeZ)
      rig.presence.mesh.position.copy(rig.position)
      // Shortest-arc yaw easing so rigs swing through turns like the player.
      let diff = rig.targetYaw - rig.yaw
      while (diff > Math.PI) diff -= Math.PI * 2
      while (diff < -Math.PI) diff += Math.PI * 2
      rig.yaw += diff * Math.min(1, step * 10)
      rig.presence.mesh.rotation.y = rig.yaw + Math.PI
      // LOD: far visitors keep interpolating but stop paying the rig
      // animation cost (and hide entirely past the budget).
      const distance = viewer
        ? Math.hypot(viewer.x - rig.position.x, viewer.z - rig.position.z)
        : 0
      const level = lodFor(distance, tier)
      rig.presence.mesh.visible = level !== 'culled'
      if (level === 'culled') continue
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
    for (const rig of this.rigs.values()) {
      this.group.remove(rig.presence.mesh)
      rig.presence.dispose()
    }
    this.rigs.clear()
  }
}
