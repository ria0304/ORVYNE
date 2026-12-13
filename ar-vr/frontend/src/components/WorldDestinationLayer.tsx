/**
 * Hosts a city destination's real interior inside the running world page.
 *
 * Walking to a street entrance no longer navigates away to a separate studio
 * page: the interior mounts over the (paused) city, the shared world session
 * records the transition, and leaving restores the exact street position and
 * vehicle. The saved venue layout is loaded the same way the Studio does.
 */
import { useCallback, useEffect, useState } from 'react'
import { VenueExplorer } from './VenueExplorer'
import { buildVenueShellPreview, getVenueBlueprint, venueCellPlacement, type CustomVenueObject } from '../lib/venues3d'
import { fromSceneDocument } from '../lib/editor'
import { getCreation, listCreations, visitDestination } from '../lib/studio'
import { findDestination } from '../lib/worldDestinations'
import type { PresenceAvatar } from '../lib/presence'
import type * as THREE from 'three'

export interface WorldDestinationLayerProps {
  destinationId: string
  onExit(): void
  onTravel(destinationId: string): void
  displayName?: string
  presenceAvatar?: PresenceAvatar
  audioMuted?: boolean
  audioVolume?: number
  /** The city's live renderer, so the interior shares one WebGL context. */
  renderer?: THREE.WebGLRenderer | null
  /** The city's scene; the venue lives in it as an offset world-space cell. */
  scene?: THREE.Scene | null
  /** Street heading at the doorway, blended into the spawn heading. */
  entryYaw?: number | null
  /** Camera pitch at the doorway, carried into the interior view. */
  entryPitch?: number | null
  /** City time of day/weather so interior light matches the street. */
  timeOfDay?: number
  weather?: 'clear' | 'cloudy' | 'rain'
  /** Luna's shared follow state; venue changes are reported back. */
  lunaFollowing?: boolean
  onLunaFollowingChange?(following: boolean): void
  /** Street entrance (world x/z) anchoring the venue cell in the city scene. */
  cellOrigin?: { x: number; z: number } | null
  /** Venue-local spot to resume at (from the shared world session). */
  initialPosition?: { x: number; z: number; yaw: number; pitch?: number } | null
  /** Venue-local position reports for reload resumption. */
  onPlayerPosition?(position: { x: number; z: number; yaw: number; pitch?: number }): void
}

interface LoadedLayout {
  objects: CustomVenueObject[]
  label: string
}

async function loadDestinationLayout(destinationId: string): Promise<LoadedLayout> {
  let next: LoadedLayout = { objects: [], label: 'No saved layout yet' }
  try {
    const result = await listCreations('environment', false, destinationId)
    const creations = result.creations
    const summary = creations.find(entry => entry.role === 'owner')
      ?? creations.find(entry => entry.role === 'editor')
      ?? creations[0]
    if (summary) {
      const creation = await getCreation(summary.creation_id)
      const state = fromSceneDocument(creation.data ?? { objects: [] })
      next = {
        objects: state.objects.map(object => ({
          id: object.id,
          assetId: object.assetId,
          position: object.position,
          rotation: object.rotation,
          scale: object.scale,
          group: object.groupId,
          label: object.name,
        })),
        label: `${creation.title} · ${creation.role === 'owner' ? 'your layout' : `shared as ${creation.role}`}`,
      }
    }
  } catch {
    /* A missing layout is not a failure: the venue's own blueprint still renders. */
  }
  return next
}

const LAYOUT_CACHE_TTL_MS = 30_000
const LAYOUT_CACHE_MAX = 8
const layoutCache = new Map<string, { promise: Promise<LoadedLayout>; expiresAt: number }>()

/**
 * Stream a destination's saved layout in ahead of arrival. The city calls
 * this when the player comes within the prefetch radius, so crossing the
 * doorway mounts the interior immediately instead of waiting on the network.
 * Entries expire quickly so Studio edits are picked up on the next approach.
 */
export function prefetchDestinationLayout(destinationId: string): Promise<LoadedLayout> {
  const now = Date.now()
  const cached = layoutCache.get(destinationId)
  if (cached && cached.expiresAt > now) return cached.promise
  if (layoutCache.size >= LAYOUT_CACHE_MAX) {
    const oldest = layoutCache.keys().next().value as string | undefined
    if (oldest) layoutCache.delete(oldest)
  }
  const promise = loadDestinationLayout(destinationId).then(layout => {
    const entry = layoutCache.get(destinationId)
    if (entry && entry.promise === promise) entry.expiresAt = Date.now() + LAYOUT_CACHE_TTL_MS
    return layout
  })
  layoutCache.set(destinationId, { promise, expiresAt: now + LAYOUT_CACHE_TTL_MS })
  return promise
}

/**
 * Streams the venue's exterior shell into the city scene while the player is
 * approaching, so the destination is a physical building at its entrance —
 * not just a pad — before the interior mounts. Shell-only (no props,
 * interactives or simulation); disposed on entry or when the player leaves
 * the approach radius.
 */
export function VenueShellPreview({ destinationId, scene, cellOrigin }: {
  destinationId: string
  scene?: THREE.Scene | null
  cellOrigin?: { x: number; z: number } | null
}) {
  const originX = cellOrigin?.x
  const originZ = cellOrigin?.z
  useEffect(() => {
    if (!scene || originX === undefined || originZ === undefined || !Number.isFinite(originX) || !Number.isFinite(originZ)) return
    const blueprint = getVenueBlueprint(destinationId)
    if (!blueprint) return
    const preview = buildVenueShellPreview(blueprint)
    const placement = venueCellPlacement({ x: originX, z: originZ }, blueprint.size)
    preview.group.name = `venue-shell-preview:${destinationId}`
    preview.group.position.set(placement.x, placement.y, placement.z)
    scene.add(preview.group)
    return () => {
      scene.remove(preview.group)
      preview.dispose()
    }
  }, [destinationId, scene, originX, originZ])
  return null
}

export function WorldDestinationLayer({ destinationId, onExit, onTravel, displayName, presenceAvatar, audioMuted, audioVolume, renderer, scene, entryYaw, entryPitch, timeOfDay, weather, lunaFollowing, onLunaFollowingChange, cellOrigin, initialPosition, onPlayerPosition }: WorldDestinationLayerProps) {
  const [layout, setLayout] = useState<LoadedLayout | null>(null)

  useEffect(() => {
    let cancelled = false
    setLayout(null)
    void prefetchDestinationLayout(destinationId).then(next => {
      if (!cancelled) setLayout(next)
    })
    return () => { cancelled = true }
  }, [destinationId])

  const handleVisit = useCallback(() => {
    const destination = findDestination(destinationId)
    if (!destination) return
    void visitDestination(destination.id, destination.category).catch(() => undefined)
  }, [destinationId])

  const handleTravel = useCallback((nextId: string) => {
    onTravel(nextId)
  }, [onTravel])

  if (!layout) {
    const destination = findDestination(destinationId)
    return (
      <div className="ory-venue" role="dialog" aria-label="Entering destination">
        <div className="ory-venue-empty">
          <p className="ory-eyebrow" role="status">Entering {destination?.name ?? destinationId}…</p>
          <button className="ory-btn ory-btn--ghost" onClick={onExit}>Back to the streets</button>
        </div>
      </div>
    )
  }

  return (
    <VenueExplorer
      key={destinationId}
      destinationId={destinationId}
      customObjects={layout.objects}
      layoutLabel={layout.label}
      displayName={displayName}
      presenceAvatar={presenceAvatar}
      audioMuted={audioMuted}
      audioVolume={audioVolume}
      renderer={renderer}
      hostScene={scene}
      embedded
      entryYaw={entryYaw}
      entryPitch={entryPitch}
      timeOfDay={timeOfDay}
      weather={weather}
      lunaFollowing={lunaFollowing}
      onLunaFollowingChange={onLunaFollowingChange}
      cellOrigin={cellOrigin}
      initialPosition={initialPosition}
      onPlayerPosition={onPlayerPosition}
      onVisit={handleVisit}
      onExit={onExit}
      onTravel={handleTravel}
    />
  )
}
