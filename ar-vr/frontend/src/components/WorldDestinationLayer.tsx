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
import type { CustomVenueObject } from '../lib/venues3d'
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
  /** City time of day/weather so interior light matches the street. */
  timeOfDay?: number
  weather?: 'clear' | 'cloudy' | 'rain'
  /** Luna's shared follow state; venue changes are reported back. */
  lunaFollowing?: boolean
  onLunaFollowingChange?(following: boolean): void
  /** Street entrance (world x/z) anchoring the venue cell in the city scene. */
  cellOrigin?: { x: number; z: number } | null
  /** Venue-local spot to resume at (from the shared world session). */
  initialPosition?: { x: number; z: number; yaw: number } | null
  /** Venue-local position reports for reload resumption. */
  onPlayerPosition?(position: { x: number; z: number; yaw: number }): void
}

interface LoadedLayout {
  objects: CustomVenueObject[]
  label: string
}

export function WorldDestinationLayer({ destinationId, onExit, onTravel, displayName, presenceAvatar, audioMuted, audioVolume, renderer, scene, entryYaw, timeOfDay, weather, lunaFollowing, onLunaFollowingChange, cellOrigin, initialPosition, onPlayerPosition }: WorldDestinationLayerProps) {
  const [layout, setLayout] = useState<LoadedLayout | null>(null)

  useEffect(() => {
    let cancelled = false
    setLayout(null)
    void (async () => {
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
      if (!cancelled) setLayout(next)
    })()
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
