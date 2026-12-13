import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { LANE_NPCS, placeAt, segmentAt, type LaneNpc } from './npcSchedule'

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
 * rig as the player. No external character files (see ASSETS.md).
 */

export interface NpcWalker {
  npc: LaneNpc
  presence: AvatarPresence
  position: THREE.Vector3
  moving: boolean
}

export interface NearestNpc {
  npc: LaneNpc
  distance: number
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
      this.walkers.push({ npc, presence, position: position.clone(), moving: false })
    }
  }

  /** Advance every neighbour toward their scheduled place for this hour. */
  update(dt: number, hour: number): void {
    const step = Math.max(0, Math.min(dt, 0.1))
    for (const walker of this.walkers) {
      const place = placeAt(walker.npc, hour)
      const dx = place.x - walker.position.x
      const dz = place.z - walker.position.z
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
      walker.presence.animate(step, {
        moving: walker.moving,
        speed: WALK_SPEED,
        onGround: true,
      })
    }
  }

  nearest(x: number, z: number, maxDistance: number): NearestNpc | null {
    let best: NearestNpc | null = null
    for (const walker of this.walkers) {
      const distance = Math.hypot(walker.position.x - x, walker.position.z - z)
      if (distance <= maxDistance && (!best || distance < best.distance)) {
        best = { npc: walker.npc, distance }
      }
    }
    return best
  }

  /** What a neighbour is doing right now, for HUD lines/debug. */
  activityOf(npcId: string, hour: number): string {
    const walker = this.walkers.find(item => item.npc.id === npcId)
    if (!walker) return ''
    if (walker.moving) return `on the way to ${segmentAt(walker.npc, hour).activity.split(' at ')[0]}`
    return segmentAt(walker.npc, hour).activity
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
