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

export interface WorldDestinationLayerProps {
  destinationId: string
  onExit(): void
  onTravel(destinationId: string): void
  displayName?: string
  presenceAvatar?: PresenceAvatar
  audioMuted?: boolean
  audioVolume?: number
}

export function WorldDestinationLayer({ destinationId, onExit, onTravel, displayName, presenceAvatar, audioMuted, audioVolume }: WorldDestinationLayerProps) {
  const [customObjects, setCustomObjects] = useState<CustomVenueObject[]>([])
  const [layoutLabel, setLayoutLabel] = useState('Loading layout…')
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let cancelled = false
    setCustomObjects([])
    setLayoutLabel('Loading layout…')
    void (async () => {
      try {
        const result = await listCreations('environment', false, destinationId)
        const creations = result.creations
        const summary = creations.find(entry => entry.role === 'owner')
          ?? creations.find(entry => entry.role === 'editor')
          ?? creations[0]
        if (cancelled) return
        if (!summary) {
          setLayoutLabel('No saved layout yet')
          return
        }
        const creation = await getCreation(summary.creation_id)
        if (cancelled) return
        const state = fromSceneDocument(creation.data ?? { objects: [] })
        setCustomObjects(state.objects.map(object => ({
          id: object.id,
          assetId: object.assetId,
          position: object.position,
          rotation: object.rotation,
          scale: object.scale,
          group: object.groupId,
          label: object.name,
        })))
        setLayoutLabel(`${creation.title} · ${creation.role === 'owner' ? 'your layout' : `shared as ${creation.role}`}`)
        setReloadKey(key => key + 1)
      } catch {
        if (!cancelled) setLayoutLabel('No saved layout yet')
      }
    })()
    return () => { cancelled = true }
  }, [destinationId])

  const handleVisit = useCallback(() => {
    const destination = findDestination(destinationId)
    if (!destination) return
    void visitDestination(destination.id, destination.category).catch(() => undefined)
  }, [destinationId])

  const handleTravel = useCallback((nextId: string) => {
    setCustomObjects([])
    onTravel(nextId)
  }, [onTravel])

  return (
    <VenueExplorer
      key={`${destinationId}:${reloadKey}`}
      destinationId={destinationId}
      customObjects={customObjects}
      layoutLabel={layoutLabel}
      displayName={displayName}
      presenceAvatar={presenceAvatar}
      audioMuted={audioMuted}
      audioVolume={audioVolume}
      onVisit={handleVisit}
      onExit={onExit}
      onTravel={handleTravel}
    />
  )
}
