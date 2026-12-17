/**
 * NPC simulation (extracted from WorldCanvas): scheduled Lane neighbours,
 * remote presence players and ambient traffic behind one update interface.
 * Pure layers (laneNpcs/remotePlayers/traffic) stay untouched; this class
 * owns their lifecycle and per-frame wiring.
 */
import * as THREE from 'three'
import { LaneNpcLayer, type NearestNpc } from '../laneNpcs'
import { RemotePlayerLayer } from '../remotePlayers'
import { AmbientTrafficLayer } from '../traffic'
import { clockState } from '../laneClock'
import type { PresencePlayer } from '../../../lib/presence'
import type { EffectiveTier } from '../quality'
import type { RemoteEmoteEvent } from '../../state/usePresence'
import type { WallCollider } from '../../../lib/collision'
import type { NpcDepthState } from '../../net/npcDepthApi'

export interface NpcFrameContext {
  dt: number
  elapsed: number
  hour: number
  playerPosition: THREE.Vector3
  wind: number
  tier: EffectiveTier
  dayIndex: number
  weather: string
  playerHasOuter: boolean
  remotePlayers: PresencePlayer[]
  remoteEmotes: Record<string, RemoteEmoteEvent>
  isNight: boolean
  /** Live street+venue colliders for neighbour detour steering. */
  colliders?: readonly WallCollider[]
  /** Server NPC-depth state keyed by npc_id (mood/energy/relationship/shop state). */
  npcDepth?: Record<string, NpcDepthState>
}

export class NpcSimulation {
  readonly lane: LaneNpcLayer
  readonly remote: RemotePlayerLayer
  readonly traffic: AmbientTrafficLayer
  private lastRemoteSync: PresencePlayer[] | null = null

  constructor(scene: THREE.Scene, onWeatherComment: (name: string, line: string) => void) {
    this.lane = new LaneNpcLayer(clockState(0).hour)
    this.lane.onWeatherComment = onWeatherComment
    scene.add(this.lane.group)
    this.remote = new RemotePlayerLayer()
    scene.add(this.remote.group)
    this.traffic = new AmbientTrafficLayer()
    scene.add(this.traffic.group)
  }

  update(ctx: NpcFrameContext): void {
    this.lane.update(ctx.dt, ctx.hour, ctx.playerPosition, ctx.wind, ctx.tier, ctx.dayIndex, ctx.weather, ctx.playerHasOuter, ctx.colliders ?? [], ctx.npcDepth ?? {})
    if (ctx.remotePlayers !== this.lastRemoteSync) {
      this.lastRemoteSync = ctx.remotePlayers
      this.remote.sync(this.lastRemoteSync)
    }
    this.remote.update(ctx.dt, ctx.elapsed, ctx.remoteEmotes, ctx.playerPosition, ctx.tier)
    // Traffic brakes for the player and for Lane pedestrians alike.
    this.traffic.update(ctx.dt, ctx.playerPosition, ctx.isNight, this.lane.positions())
  }

  nearest(x: number, z: number, maxDistance: number): NearestNpc | null {
    return this.lane.nearest(x, z, maxDistance)
  }

  /** Live NPC positions for vehicle pedestrian avoidance. */
  pedestrianPositions(): { x: number; z: number }[] {
    return this.lane.positions()
  }

  requestWave(npcId: string): void {
    this.lane.requestWave(npcId)
  }

  heardBond(speakerId: string, x: number, z: number): string | null {
    return this.lane.heardBond(speakerId, x, z)
  }

  dispose(): void {
    this.lane.dispose()
    this.remote.dispose()
    this.traffic.dispose()
  }
}
