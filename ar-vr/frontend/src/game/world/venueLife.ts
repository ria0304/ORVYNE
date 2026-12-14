import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import type { AvatarProps } from '../avatar/types'
import { localToWorld, venuePlacement, worldToLocal, type DestinationSite } from './destinations'
import type { VenueBlueprint } from '../../lib/venues3d'

/**
 * Ambient life inside a streamed destination (Priority 1): two rigged
 * figures (same createAvatar rig as the player and Lane neighbours) who
 * stroll a small loop inside the venue, pause, and turn to greet the player
 * when they come close. Built when the cell streams in and disposed when it
 * unloads — venue interiors never carry permanent NPC geometry.
 */

const CAST: { type: AvatarProps['type']; primary: number; secondary: number; outfit: string[] }[] = [
  { type: 'human', primary: 0x7a4a63, secondary: 0xd8b98a, outfit: ['#7A4A63', '#3A2D4A'] },
  { type: 'elf', primary: 0x3f6b56, secondary: 0xe9dcc6, outfit: ['#3F6B56', '#8A6B4D'] },
  { type: 'human', primary: 0x4a5a7a, secondary: 0x9aa2ad, outfit: ['#4A5A7A', '#23202A'] },
  { type: 'cat', primary: 0xa9522f, secondary: 0xd8b98a, outfit: ['#A9522F'] },
]

interface Walker {
  presence: AvatarPresence
  /** Venue-local position (metres). */
  local: THREE.Vector3
  waypoints: { x: number; z: number }[]
  target: number
  pauseUntil: number
  greeted: boolean
  waveUntil: number
}

function hashString(value: string): number {
  let hash = 0
  for (let i = 0; i < value.length; i++) hash = (hash * 31 + value.charCodeAt(i)) >>> 0
  return hash
}

export class VenueLifeLayer {
  readonly group = new THREE.Group()
  private walkers: Walker[] = []
  private disposed = false

  private readonly size: { width: number; depth: number }
  private readonly placement: ReturnType<typeof venuePlacement>

  constructor(
    scene: THREE.Scene,
    private readonly site: DestinationSite,
    blueprint: VenueBlueprint,
  ) {
    this.group.name = `venue-life:${site.destinationId}`
    this.size = blueprint.size
    this.placement = venuePlacement(site, blueprint.size)
    const { width, depth } = blueprint.size
    const rx = Math.max(2, width / 4 - 1)
    const rz = Math.max(2, depth / 4 - 1)
    const loop = [
      { x: -rx, z: -rz }, { x: rx, z: -rz }, { x: rx, z: rz * 0.4 }, { x: 0, z: rz }, { x: -rx, z: rz * 0.4 },
    ]
    const seed = hashString(site.destinationId)
    for (let i = 0; i < 2; i++) {
      const cast = CAST[(seed + i * 2) % CAST.length]
      const presence = createAvatar(
        { type: cast.type, primary: cast.primary, secondary: cast.secondary },
        cast.outfit.map((color, index) => ({
          kind: (index === 0 ? 'outer' : 'bottom') as 'outer' | 'bottom',
          slot: index === 0 ? 'outer' : 'bottom',
          color,
          name: 'venue-life outfit',
        })),
      )
      const startIndex = (seed + i * 2) % loop.length
      const start = loop[startIndex]
      const world = localToWorld(site, this.size, start)
      presence.mesh.position.set(world.x, 0, world.z)
      this.group.add(presence.mesh)
      this.walkers.push({
        presence,
        local: new THREE.Vector3(start.x, 0, start.z),
        waypoints: loop,
        target: (startIndex + 1) % loop.length,
        pauseUntil: 0,
        greeted: false,
        waveUntil: -1,
      })
    }
    scene.add(this.group)
  }

  update(dt: number, elapsed: number, playerWorld: { x: number; z: number }) {
    if (this.disposed) return
    const step = Math.max(0, Math.min(dt, 0.1))
    const playerLocal = worldToLocal(this.site, this.size, playerWorld)
    for (const walker of this.walkers) {
      const target = walker.waypoints[walker.target]
      const dx = target.x - walker.local.x
      const dz = target.z - walker.local.z
      const distance = Math.hypot(dx, dz)
      let moving = false
      const playerDistance = Math.hypot(playerLocal.x - walker.local.x, playerLocal.z - walker.local.z)
      if (playerDistance < 2.2 && !walker.greeted) walker.greeted = true
      if (playerDistance < 2.2) {
        // Greet: face the player and wave once per approach.
        if (elapsed > walker.waveUntil && walker.waveUntil < 0) walker.waveUntil = elapsed + 1.4
        walker.presence.mesh.rotation.y = this.placement.yaw
          + Math.atan2(playerLocal.x - walker.local.x, playerLocal.z - walker.local.z)
      } else if (elapsed >= walker.pauseUntil) {
        walker.greeted = false
        walker.waveUntil = -1
        if (distance > 0.2) {
          const move = Math.min(distance, 0.95 * step)
          walker.local.x += (dx / distance) * move
          walker.local.z += (dz / distance) * move
          walker.presence.mesh.rotation.y = this.placement.yaw + Math.atan2(dx, dz)
          moving = true
        } else {
          walker.target = (walker.target + 1) % walker.waypoints.length
          walker.pauseUntil = elapsed + 1.6
        }
      }
      const world = localToWorld(this.site, this.size, walker.local)
      walker.presence.mesh.position.set(world.x, 0, world.z)
      walker.presence.animate(step, {
        moving,
        speed: 0.95,
        onGround: true,
        emote: elapsed < walker.waveUntil ? 'wave' : 'none',
      })
    }
  }

  dispose(scene: THREE.Scene) {
    this.disposed = true
    for (const walker of this.walkers) walker.presence.dispose()
    this.walkers = []
    scene.remove(this.group)
  }
}
