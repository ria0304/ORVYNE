import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { bondLineAt, LANE_NPCS, placeAt, segmentAt, waypointFor, type LaneNpc } from './npcSchedule'
import { lookAngles } from './characterLife'
import { lodFor, lodRanges, wantsDetail } from './lod'
import type { EffectiveTier } from './quality'

/**
 * Animated neighbours on the Lane (Pack 1).
 *
 * Each neighbour is a real rigged figure from lib/avatar.createAvatar
 * (the same parametric rig as the player), walked toward whatever place
 * npcSchedule names for the current world hour. At their place they idle
 * with the rig's breathing/blink animation; en route they play the walk
 * cycle. No per-frame allocations in the update loop.
 *
 * Pack 2: figures are dressed (per-NPC outfits from npcSchedule) and vary
 * in rig form (human/elf/cat) — all through the same tested parametric
 * rig as the player. No external character files (see report/ar-vr/ASSETS.md).
 */

export interface NpcWalker {
  npc: LaneNpc
  presence: AvatarPresence
  position: THREE.Vector3
  moving: boolean
  /** Seconds of wave emote remaining (Pack 2). */
  waveRemaining: number
  /** Cached rig meshes for the shadow-range gate (R2 A2). */
  parts: THREE.Mesh[]
  /** Current shadow-casting state of `parts` (toggled by distance). */
  casting: boolean
  /** Face-feature meshes (eyes/brows/nose/mouth/blush), hidden far away. */
  faceParts: THREE.Mesh[]
  faceVisible: boolean
}

export interface NearestNpc {
  npc: LaneNpc
  distance: number
  x: number
  z: number
}

const WALK_SPEED = 1.35 // m/s, a Lane stroll

export class LaneNpcLayer {
  readonly group = new THREE.Group()
  private walkers: NpcWalker[] = []

  constructor(startHour: number) {
    this.group.name = 'lane-npcs'
    for (const npc of LANE_NPCS) {
      const presence = createAvatar(
        { type: npc.avatarType, primary: npc.primary, secondary: npc.secondary },
        npc.outfit.map(item => ({
          kind: item.kind,
          slot: item.slot,
          color: item.color,
          name: item.name,
        })),
      )
      const place = placeAt(npc, startHour)
      const position = new THREE.Vector3(place.x, 0, place.z)
      presence.mesh.position.copy(position)
      this.group.add(presence.mesh)
      const parts: THREE.Mesh[] = []
      presence.mesh.traverse(obj => { if ((obj as THREE.Mesh).isMesh) parts.push(obj as THREE.Mesh) })
      const faceParts = parts.filter(part =>
        /eye|brow|nose|mouth|blush/.test(part.name))
      this.walkers.push({ npc, presence, position: position.clone(), moving: false, waveRemaining: 0, parts, casting: true, faceParts, faceVisible: true })
    }
  }

  /** Ask a neighbour to wave (called when the player talks to them). */
  requestWave(npcId: string): void {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (walker) walker.waveRemaining = 1.4
  }

  /**
   * Advance every neighbour toward their scheduled place for this hour.
   * When `player` is given and within 3 m, the neighbour turns their head
   * to look at the player (Pack 2 character life).
   */
  update(dt: number, hour: number, player?: { x: number; z: number }, wind = 0, tier: EffectiveTier = 'medium', dayIndex = 0): void {
    const step = Math.max(0, Math.min(dt, 0.1))
    for (const walker of this.walkers) {
      // Priority 5: weekend routines + door-aware steering so neighbours
      // enter the boutique/café through their doorways, never the walls.
      const place = placeAt(walker.npc, hour, dayIndex)
      const target = waypointFor(place, walker.position)
      const dx = target.x - walker.position.x
      const dz = target.z - walker.position.z
      const distance = Math.hypot(dx, dz)
      if (distance > 0.25 && step > 0) {
        const move = Math.min(distance, WALK_SPEED * step)
        walker.position.x += (dx / distance) * move
        walker.position.z += (dz / distance) * move
        // Face pointed at the local +Z face (eyes sit at +Z in lib/avatar).
        walker.presence.mesh.rotation.y = Math.atan2(dx, dz)
        walker.moving = true
      } else {
        walker.moving = false
      }
      walker.presence.mesh.position.copy(walker.position)
      // LOD: far neighbours stop animating (and are hidden) instead of paying
      // a full rig update every frame; the schedule keeps their position true.
      const playerDistance = player
        ? Math.hypot(player.x - walker.position.x, player.z - walker.position.z)
        : 0
      const level = lodFor(playerDistance, tier)
      // R2 A2: rigs hide 10 m before the animation-cull range (a full rig is
      // ~35 draw calls; at 30-40 m on Medium the Lane fog masks the swap).
      const withinRenderRange = playerDistance <= Math.max(18, lodRanges(tier).reduced - 10)
      walker.presence.mesh.visible = level !== 'culled' && withinRenderRange
      if (level === 'culled' || !withinRenderRange) continue
      // R2 A2: only neighbours near the player pay into the shadow pass
      // (each rig is ~35 casters; distant shadows are unreadable at Lane scale).
      const wantCast = playerDistance <= 16
      if (wantCast !== walker.casting) {
        walker.casting = wantCast
        for (const part of walker.parts) part.castShadow = wantCast
      }
      // R2 A2: centimetre face features are subpixel beyond ~6 m; hide them
      // there (they reappear for conversations, where the blink/smile reads).
      const wantFace = playerDistance <= 6
      if (wantFace !== walker.faceVisible) {
        walker.faceVisible = wantFace
        for (const part of walker.faceParts) part.visible = wantFace
      }
      let lookYaw = 0
      let lookPitch = 0
      if (player && wantsDetail(playerDistance, tier) && playerDistance <= 3 && playerDistance > 0.01) {
        const angles = lookAngles(
          walker.presence.mesh.rotation.y,
          walker.position.x, walker.position.z, 1.5,
          player.x, player.z, 1.5,
        )
        lookYaw = angles.yaw
        lookPitch = angles.pitch
      }
      const waving = level === 'full' && walker.waveRemaining > 0
      if (waving) walker.waveRemaining = Math.max(0, walker.waveRemaining - step)
      walker.presence.animate(step, {
        moving: walker.moving,
        speed: WALK_SPEED,
        onGround: true,
        lookYaw,
        lookPitch,
        emote: waving ? 'wave' : 'none',
        wind,
        // Background actors skip the per-vertex cloth solver; the local
        // player avatar keeps it. Big win for many simultaneous NPCs.
        cloth: false,
      })
    }
  }

  nearest(x: number, z: number, maxDistance: number): NearestNpc | null {
    let best: NearestNpc | null = null
    for (const walker of this.walkers) {
      const distance = Math.hypot(walker.position.x - x, walker.position.z - z)
      if (distance <= maxDistance && (!best || distance < best.distance)) {
        best = { npc: walker.npc, distance, x: walker.position.x, z: walker.position.z }
      }
    }
    return best
  }

  /** What a neighbour is doing right now, for HUD lines/debug. */
  activityOf(npcId: string, hour: number, dayIndex?: number): string {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (!walker) return ''
    if (walker.moving) return `on the way to ${segmentAt(walker.npc, hour, dayIndex).activity.split(' at ')[0]}`
    return segmentAt(walker.npc, hour, dayIndex).activity
  }

  /**
   * Relationship line (Priority 5): if `speakerId` is near the player and
   * another neighbour they have a bond note about is also nearby, return
   * that note so conversations visibly carry Lane relationships/memories.
   */
  heardBond(speakerId: string, x: number, z: number, radius = 4.5): string | null {
    const speaker = this.walkers.find(item => item.npc.id === speakerId)
    if (!speaker) return null
    for (const other of this.walkers) {
      if (other.npc.id === speakerId) continue
      const distance = Math.hypot(other.position.x - x, other.position.z - z)
      if (distance > radius) continue
      const note = bondLineAt(speaker.npc, other.npc.id)
      if (note) return note
    }
    return null
  }

  positions(): { id: string; x: number; z: number }[] {
    return this.walkers.map(walker => ({
      id: walker.npc.id,
      x: walker.position.x,
      z: walker.position.z,
    }))
  }

  dispose(): void {
    for (const walker of this.walkers) {
      this.group.remove(walker.presence.mesh)
      walker.presence.dispose()
    }
    this.walkers = []
  }
}
