/**
 * ECHOES — "The Lane Remembers" client rendering + capture.
 *
 * Ghost replays are capped, distance-culled and instanced from the same
 * parametric avatar pipeline as the player, so the venue baseline is not
 * regressed. Every visible echo also carries a cheap shimmer ring marker, and
 * if the avatar pipeline cannot build a rig the marker alone remains (an
 * honest fallback, never a silent hole). Reduced motion keeps the ghost still.
 */
import * as THREE from 'three'
import { createAvatar, type AvatarPresence } from '../../lib/avatar'
import { garmentKind } from '../../lib/garment'
import type { EffectiveTier } from './quality'
import { lodFor } from './lod'

export interface EchoOutfitItem {
  item_id: string
  slot?: string
  name?: string
  category?: string
  color?: string
  owned?: boolean
  shop?: {
    kind: string
    product_id: string
    name: string
    price: number | null
    currency: string
    location: string
  }
}

export interface EchoKeyframe {
  t: number
  x: number
  y: number
  z: number
  yaw: number
}

export interface EchoView {
  echo_id: string
  anchor_id: string
  district: string
  activity_id: string
  pose_keyframes: EchoKeyframe[]
  outfit: EchoOutfitItem[]
  jewellery?: EchoOutfitItem[]
  palette?: string[]
  age_seconds: number
  age_label: string
  owner_label: string
  mine: boolean
}

export interface EchoAnchor {
  anchor_id: string
  label: string
  x: number
  z: number
  district: string
  kind: string
  venue_id: string | null
}

export interface EchoInspect extends EchoView {
  try_on: EchoOutfitItem[]
  missing: EchoOutfitItem[]
  saved_to_inspiration: boolean
  owner_consents: boolean
}

/** Hard cap on simultaneously rendered ghosts (perf budget). */
export const MAX_VISIBLE_ECHOES = 8
/** Ghosts fade out past this distance and are not drawn beyond it. */
export const ECHO_FADE_DISTANCE = 34
export const ECHO_MAX_DISTANCE = 46

export function echoOutfitToPieces(echo: Pick<EchoView, 'outfit' | 'jewellery'>) {
  const rows = [...(echo.outfit ?? []), ...(echo.jewellery ?? [])]
  const seen = new Set<string>()
  return rows
    .filter(item => item.item_id)
    .filter(item => {
      const key = `${item.slot ?? ''}:${item.item_id}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .map(item => ({
      kind: garmentKind(`${item.category ?? ''} ${item.slot ?? ''}`),
      slot: item.slot,
      color: item.color,
      name: item.name,
    }))
}

const RING_GEOMETRY = new THREE.RingGeometry(0.42, 0.58, 20)
const RING_MATERIAL = new THREE.MeshBasicMaterial({
  color: 0x9fe8ff, transparent: true, opacity: 0.45, side: THREE.DoubleSide, depthWrite: false,
})

interface Ghost {
  echo: EchoView
  presence: AvatarPresence | null
  ring: THREE.Mesh
  base: THREE.Vector3
  duration: number
}

/** Interpolate a keyframed position at time `t` (seconds, wrapping). */
export function echoPoseAt(frames: EchoKeyframe[], t: number): { x: number; y: number; z: number; yaw: number } {
  if (!frames.length) return { x: 0, y: 0, z: 0, yaw: 0 }
  const duration = Math.max(1, frames[frames.length - 1].t || 1)
  const at = ((t % duration) + duration) % duration
  let previous = frames[0]
  for (const frame of frames) {
    if (frame.t >= at) {
      const span = Math.max(0.0001, frame.t - previous.t)
      const k = Math.max(0, Math.min(1, (at - previous.t) / span))
      return {
        x: previous.x + (frame.x - previous.x) * k,
        y: previous.y + (frame.y - previous.y) * k,
        z: previous.z + (frame.z - previous.z) * k,
        yaw: previous.yaw + (frame.yaw - previous.yaw) * k,
      }
    }
    previous = frame
  }
  const last = frames[frames.length - 1]
  return { x: last.x, y: last.y, z: last.z, yaw: last.yaw }
}

function makeGhostMaterial(root: THREE.Object3D): void {
  root.traverse(object => {
    const mesh = object as THREE.Mesh
    if (!mesh.isMesh) return
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
    for (const material of materials) {
      const standard = material as THREE.MeshStandardMaterial
      standard.transparent = true
      standard.opacity = Math.min(0.42, standard.opacity ?? 1)
      standard.depthWrite = false
      standard.emissive?.setHex?.(0x2a6a8a)
      standard.needsUpdate = true
    }
    mesh.castShadow = false
    mesh.receiveShadow = false
  })
}

export class EchoLayer {
  readonly group = new THREE.Group()
  private ghosts = new Map<string, Ghost>()
  /** When the avatar pipeline is unavailable, draw markers only. */
  constructor(private readonly markerOnly = false) {
    this.group.name = 'echoes'
  }

  sync(echoes: EchoView[]): void {
    const seen = new Set<string>()
    for (const echo of echoes) {
      seen.add(echo.echo_id)
      if (this.ghosts.has(echo.echo_id)) continue
      const base = new THREE.Vector3(
        echo.pose_keyframes[0]?.x ?? 0,
        echo.pose_keyframes[0]?.y ?? 0,
        echo.pose_keyframes[0]?.z ?? 0,
      )
      let presence: AvatarPresence | null = null
      if (!this.markerOnly) {
        try {
          presence = createAvatar(undefined, echoOutfitToPieces(echo))
          makeGhostMaterial(presence.mesh)
          presence.mesh.position.copy(base)
          presence.mesh.name = `echo:${echo.echo_id}`
          this.group.add(presence.mesh)
        } catch {
          presence = null
        }
      }
      const ring = new THREE.Mesh(RING_GEOMETRY, RING_MATERIAL)
      ring.rotation.x = -Math.PI / 2
      ring.position.set(base.x, 0.03, base.z)
      ring.name = `echo-marker:${echo.echo_id}`
      this.group.add(ring)
      const duration = Math.max(1, echo.pose_keyframes[echo.pose_keyframes.length - 1]?.t ?? 4)
      this.ghosts.set(echo.echo_id, { echo, presence, ring, base, duration })
    }
    for (const [id, ghost] of this.ghosts) {
      if (seen.has(id)) continue
      this.disposeGhost(ghost)
      this.ghosts.delete(id)
    }
  }

  private disposeGhost(ghost: Ghost): void {
    if (ghost.presence) {
      this.group.remove(ghost.presence.mesh)
      ghost.presence.dispose()
    }
    this.group.remove(ghost.ring)
  }

  /** Nearest echo within `radius` of the viewer, for the inspect prompt. */
  nearest(viewer: { x: number; z: number }, radius = 3.4, tier: EffectiveTier = 'medium'): EchoView | null {
    let best: EchoView | null = null
    let bestDistance = radius
    for (const ghost of this.ghosts.values()) {
      if (lodFor(Math.hypot(viewer.x - ghost.base.x, viewer.z - ghost.base.z), tier) === 'culled') continue
      const distance = Math.hypot(viewer.x - ghost.base.x, viewer.z - ghost.base.z)
      if (distance < bestDistance) {
        bestDistance = distance
        best = ghost.echo
      }
    }
    return best
  }

  update(
    dt: number,
    elapsed: number,
    viewer: { x: number; z: number },
    tier: EffectiveTier = 'medium',
    reducedMotion = false,
  ): void {
    type Ranked = { ghost: Ghost; distance: number }
    const ranked: Ranked[] = []
    for (const ghost of this.ghosts.values()) {
      const distance = Math.hypot(viewer.x - ghost.base.x, viewer.z - ghost.base.z)
      ranked.push({ ghost, distance })
    }
    ranked.sort((a, b) => a.distance - b.distance)
    const visible = new Set(ranked.slice(0, MAX_VISIBLE_ECHOES).map(entry => entry.ghost))

    for (const { ghost, distance } of ranked) {
      const withinBudget = visible.has(ghost)
      const level = lodFor(distance, tier)
      const shown = withinBudget && level !== 'culled' && distance <= ECHO_MAX_DISTANCE
      const fade = shown ? Math.max(0, Math.min(1, (ECHO_FADE_DISTANCE - distance) / (ECHO_FADE_DISTANCE - 20))) : 0
      ghost.ring.visible = shown
      ;(ghost.ring.material as THREE.MeshBasicMaterial).opacity = 0.15 + 0.4 * fade
      if (ghost.presence) {
        ghost.presence.mesh.visible = shown
        if (shown) {
          if (!reducedMotion) {
            const pose = echoPoseAt(ghost.echo.pose_keyframes, elapsed)
            ghost.presence.mesh.position.set(pose.x, pose.y, pose.z)
            ghost.presence.mesh.rotation.y = pose.yaw + Math.PI
          }
          // Reduced motion: a still, faint tableau at the anchor, no animation.
          ghost.presence.animate(reducedMotion ? 0 : Math.min(dt, 0.1), {
            moving: !reducedMotion,
            speed: 1.6,
            onGround: true,
            emote: reducedMotion ? 'none' : activityEmote(ghost.echo.activity_id),
            cloth: false,
          })
        }
      }
    }
  }

  /** Echo ids currently rendered (tests/debug). */
  visibleIds(): string[] {
    return [...this.ghosts.values()].filter(ghost => ghost.presence?.mesh.visible ?? ghost.ring.visible)
      .map(ghost => ghost.echo.echo_id)
  }

  get size(): number {
    return this.ghosts.size
  }

  dispose(): void {
    for (const ghost of this.ghosts.values()) this.disposeGhost(ghost)
    this.ghosts.clear()
  }
}

export function activityEmote(activity: string): 'wave' | 'twirl' | 'pose' | 'dance' | 'none' {
  switch (activity) {
    case 'dance':
    case 'boutique_stage':
      return 'dance'
    case 'high_five':
    case 'fountain_photo':
      return 'wave'
    case 'outfit_swap':
      return 'twirl'
    default:
      return 'pose'
  }
}

/**
 * Samples the local player's pose at a low rate while an anchor moment is
 * being made. Bounded to 8 s / 16 samples exactly like the server contract.
 */
export class EchoSampler {
  private frames: EchoKeyframe[] = []
  private startedAt = 0
  private lastSample = -1

  constructor(private readonly interval = 0.5, private readonly maxSeconds = 8) {}

  start(elapsed: number): void {
    this.frames = []
    this.startedAt = elapsed
    this.lastSample = -1
  }

  sample(elapsed: number, pose: { x: number; y: number; z: number; yaw: number }): void {
    const t = elapsed - this.startedAt
    if (t < 0 || t > this.maxSeconds) return
    if (this.lastSample >= 0 && t - this.lastSample < this.interval) return
    if (this.frames.length >= 16) return
    this.lastSample = t
    this.frames.push({
      t: Math.round(t * 1000) / 1000,
      x: pose.x, y: pose.y, z: pose.z, yaw: pose.yaw,
    })
  }

  get frameCount(): number {
    return this.frames.length
  }

  framesForUpload(): EchoKeyframe[] {
    // Always include a t=0 origin so the ghost has a definite start.
    if (!this.frames.length) return []
    if (this.frames[0].t > 0) {
      return [{ ...this.frames[0], t: 0 }, ...this.frames]
    }
    return [...this.frames]
  }
}
