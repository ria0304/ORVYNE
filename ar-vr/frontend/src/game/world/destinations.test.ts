import { describe, expect, it } from 'vitest'
import { DESTINATIONS } from '../../lib/worldDestinations'
import { getVenueBlueprint } from '../../lib/venues3d'
import {
  CITY_BOUNDS, DESTINATION_SITES, DOOR_GAP, FACADE_WIDTH, LOBBY_DEPTH,
  cellOriginForIndex, insideLobby, localToWorld, siteForDestination,
  siteNearEntrance, sitesCoverCatalogue, venueWorldBounds, worldToLocal,
  yawFacing,
} from './destinations'

describe('destination sites (persistent world layout)', () => {
  it('covers all 24 catalogue destinations exactly once', () => {
    expect(DESTINATIONS).toHaveLength(24)
    expect(DESTINATION_SITES).toHaveLength(24)
    expect(sitesCoverCatalogue()).toBe(true)
    const ids = DESTINATION_SITES.map(site => site.destinationId)
    expect(new Set(ids).size).toBe(24)
    for (const destination of DESTINATIONS) {
      const site = siteForDestination(destination.id)
      expect(site, destination.id).toBeTruthy()
      expect(site?.name).toBe(destination.name)
      expect(site?.category).toBe(destination.category)
      // Every destination has a real 3D blueprint to stream in.
      expect(getVenueBlueprint(destination.id), destination.id).toBeTruthy()
    }
  })

  it('places every entrance inside the city bounds with the lobby inside the lot', () => {
    for (const site of DESTINATION_SITES) {
      expect(site.entrance.x).toBeGreaterThanOrEqual(CITY_BOUNDS.minX)
      expect(site.entrance.x).toBeLessThanOrEqual(CITY_BOUNDS.maxX)
      expect(site.entrance.z).toBeGreaterThanOrEqual(CITY_BOUNDS.minZ)
      expect(site.entrance.z).toBeLessThanOrEqual(CITY_BOUNDS.maxZ)
      // The return spot sits on the pavement, outside the front line.
      expect(site.returnSpot.x).toBeGreaterThanOrEqual(CITY_BOUNDS.minX)
      expect(site.returnSpot.x).toBeLessThanOrEqual(CITY_BOUNDS.maxX)
      // Lobby trigger is inside the lobby depth, off the street.
      const lobbyDepth = Math.hypot(
        site.lobbyPoint.x - site.entrance.x,
        site.lobbyPoint.z - site.entrance.z,
      )
      expect(lobbyDepth).toBeLessThan(LOBBY_DEPTH)
      expect(lobbyDepth).toBeGreaterThan(1)
    }
    expect(FACADE_WIDTH).toBeGreaterThan(DOOR_GAP)
  })

  it('keeps facades from overlapping on the same frontage', () => {
    // Group by frontage line (same entrance coordinate along the facing axis).
    const lines = new Map<string, { along: number }[]>()
    for (const site of DESTINATION_SITES) {
      const vertical = site.outward.z !== 0 // frontage runs east-west
      const key = vertical ? `z=${site.entrance.z}` : `x=${site.entrance.x}`
      const list = lines.get(key) ?? []
      list.push({ along: vertical ? site.entrance.x : site.entrance.z })
      lines.set(key, list)
    }
    for (const list of lines.values()) {
      const sorted = list.map(entry => entry.along).sort((a, b) => a - b)
      for (let i = 1; i < sorted.length; i++) {
        expect(sorted[i] - sorted[i - 1]).toBeGreaterThanOrEqual(FACADE_WIDTH - 0.01)
      }
    }
  })

  it('assigns non-overlapping interior cells on the far grid', () => {
    const origins = DESTINATION_SITES.map(site => site.cellOrigin)
    expect(new Set(origins.map(o => `${o.x},${o.z}`)).size).toBe(24)
    for (const site of DESTINATION_SITES) {
      const blueprint = getVenueBlueprint(site.destinationId)!
      const bounds = venueWorldBounds(site, blueprint.size)
      // Cells stay far from the city so nothing renders through fog/camera far.
      expect(bounds.minX).toBeGreaterThan(300)
      // No two cell bounds overlap.
      for (const other of DESTINATION_SITES) {
        if (other === site) continue
        const otherBounds = venueWorldBounds(other, getVenueBlueprint(other.destinationId)!.size)
        const overlap = bounds.minX < otherBounds.maxX && otherBounds.minX < bounds.maxX
          && bounds.minZ < otherBounds.maxZ && otherBounds.minZ < bounds.maxZ
        expect(overlap, `${site.destinationId} vs ${other.destinationId}`).toBe(false)
      }
    }
    expect(cellOriginForIndex(0)).toEqual({ x: 400, z: 240 })
    expect(cellOriginForIndex(24)).toEqual({ x: 400 + 4 * 46, z: 240 - 4 * 46 })
  })

  it('round-trips venue-local and world coordinates', () => {
    const site = siteForDestination('orvyne-museum')!
    const world = localToWorld(site, { x: 3, z: -4 })
    expect(world).toEqual({ x: site.cellOrigin.x + 3, z: site.cellOrigin.z - 4 })
    expect(worldToLocal(site, world)).toEqual({ x: 3, z: -4 })
  })

  it('finds the nearest entrance and lobby trigger', () => {
    const site = siteForDestination('jewellery-district')!
    expect(siteNearEntrance(site.entrance.x + 1, site.entrance.z)?.destinationId).toBe(site.destinationId)
    expect(siteNearEntrance(site.entrance.x + 10, site.entrance.z)).toBeNull()
    expect(insideLobby(site, site.lobbyPoint.x, site.lobbyPoint.z)).toBe(true)
    expect(insideLobby(site, site.returnSpot.x, site.returnSpot.z)).toBe(false)
  })

  it('faces return spots out to the street', () => {
    // Forward (-sin yaw, -cos yaw) must equal the outward vector.
    for (const site of DESTINATION_SITES) {
      expect(-Math.sin(site.returnSpot.yaw)).toBeCloseTo(site.outward.x)
      expect(-Math.cos(site.returnSpot.yaw)).toBeCloseTo(site.outward.z)
      expect(yawFacing({ x: site.outward.x, z: site.outward.z })).toBeCloseTo(site.returnSpot.yaw)
    }
  })
})
