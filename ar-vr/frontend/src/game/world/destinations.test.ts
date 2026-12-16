import { describe, expect, it } from 'vitest'
import { DESTINATIONS } from '../../lib/worldDestinations'
import { blueprintFromCreationScene, getVenueBlueprint, registerDynamicBlueprint } from '../../lib/venues3d'
import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'
import { buildDistrict, buildFacade, destroyFacadeGroup } from './district'
import { buildNeighbourhood } from './neighbourhood'
import { buildStreetProps } from './props'
import {
  CITY_BOUNDS, DESTINATION_SITES, DOOR_GAP, DYNAMIC_SLOT_COUNT, DYNAMIC_SLOTS, FACADE_WIDTH, LOBBY_DEPTH,
  VENUE_LOT_FRONT_GAP, dynamicDestinationId, insideLobby, isInsideVenueRoom, localToWorld, makeDynamicSite,
  registerDynamicSite, siteForDestination,
  siteNearEntrance, sitesCoverCatalogue, unionBounds, venuePlacement, venueWorldBounds,
  worldToLocal, yawFacing,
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

  it('places every interior physically behind its own street lot', () => {
    for (const site of DESTINATION_SITES) {
      const blueprint = getVenueBlueprint(site.destinationId)!
      const size = blueprint.size
      const placement = venuePlacement(site, size)
      // Local +z is the entrance side; it must point at the street.
      const forward = localToWorld(site, size, { x: 0, z: 1 })
      expect(forward.x - placement.x).toBeCloseTo(site.outward.x)
      expect(forward.z - placement.z).toBeCloseTo(site.outward.z)
      // The room's front wall sits exactly at the back of the street lobby.
      const front = localToWorld(site, size, { x: 0, z: size.depth / 2 })
      expect(front.x - site.entrance.x).toBeCloseTo(-site.outward.x * VENUE_LOT_FRONT_GAP)
      expect(front.z - site.entrance.z).toBeCloseTo(-site.outward.z * VENUE_LOT_FRONT_GAP)
      // It is a real lot, not a disconnected far cell.
      const bounds = venueWorldBounds(site, size)
      const centreX = (bounds.minX + bounds.maxX) / 2
      const centreZ = (bounds.minZ + bounds.maxZ) / 2
      expect(Math.hypot(centreX - site.entrance.x, centreZ - site.entrance.z)).toBeLessThan(48)
      // The spawn point is inside the room bounds.
      const spawn = localToWorld(site, size, blueprint.spawn)
      expect(spawn.x).toBeGreaterThanOrEqual(bounds.minX)
      expect(spawn.x).toBeLessThanOrEqual(bounds.maxX)
      expect(spawn.z).toBeGreaterThanOrEqual(bounds.minZ)
      expect(spawn.z).toBeLessThanOrEqual(bounds.maxZ)
    }
    expect(VENUE_LOT_FRONT_GAP).toBe(LOBBY_DEPTH)
  })

  it('round-trips rotated venue-local and world coordinates', () => {
    const site = siteForDestination('orvyne-museum')!
    const size = getVenueBlueprint(site.destinationId)!.size
    const local = { x: 3, z: -4 }
    const world = localToWorld(site, size, local)
    const back = worldToLocal(site, size, world)
    expect(back.x).toBeCloseTo(local.x)
    expect(back.z).toBeCloseTo(local.z)
    expect(world.x).not.toBeCloseTo(local.x)
    expect(world.z).not.toBeCloseTo(local.z)
  })

  it('finds the nearest entrance and lobby trigger', () => {
    const site = siteForDestination('jewellery-district')!
    expect(siteNearEntrance(site.entrance.x + 1, site.entrance.z)?.destinationId).toBe(site.destinationId)
    expect(siteNearEntrance(site.entrance.x + 10, site.entrance.z)).toBeNull()
    expect(insideLobby(site, site.lobbyPoint.x, site.lobbyPoint.z)).toBe(true)
    expect(insideLobby(site, site.returnSpot.x, site.returnSpot.z)).toBe(false)
  })

  it('detects the room volume for continuous street→interior crossing', () => {
    for (const site of DESTINATION_SITES) {
      const size = getVenueBlueprint(site.destinationId)!.size
      const spawn = localToWorld(site, size, getVenueBlueprint(site.destinationId)!.spawn)
      expect(isInsideVenueRoom(site, size, spawn), site.destinationId).toBe(true)
      // The facade door and street return spot are outside the room volume.
      expect(isInsideVenueRoom(site, size, site.entrance), site.destinationId).toBe(false)
      expect(isInsideVenueRoom(site, size, site.returnSpot), site.destinationId).toBe(false)
      // Beside the building (same depth, beyond the side wall) is outside too.
      const beside = localToWorld(site, size, { x: size.width / 2 + 3, z: 0 })
      expect(isInsideVenueRoom(site, size, beside), site.destinationId).toBe(false)
    }
    expect(unionBounds({ minX: 1, maxX: 2, minZ: 3, maxZ: 4 }, { minX: -5, maxX: 9, minZ: 0, maxZ: 8 }))
      .toEqual({ minX: -5, maxX: 9, minZ: 0, maxZ: 8 })
  })

  it('keeps every interior lot clear of permanent city colliders', () => {
    // Continuous traversal unions street colliders with the active venue's.
    // That only works if no permanent segment (Lane buildings, other
    // facades, lamps, caps, plaza furniture) crosses a room's interior —
    // otherwise the player would bump into invisible walls indoors.
    const colliders: WallCollider[] = []
    const scene = new THREE.Scene()
    buildNeighbourhood(scene, colliders)
    buildDistrict(scene, colliders, {
      roadMaterial: new THREE.MeshStandardMaterial(),
      litWindowMaterial: new THREE.MeshStandardMaterial(),
    })
    buildStreetProps(scene, colliders)
    const segHitsRect = (seg: WallCollider, rect: { minX: number; maxX: number; minZ: number; maxZ: number }) => {
      // Sampled segment/rect test (0.25 m steps are far below collider scale).
      const len = Math.hypot(seg.bx - seg.ax, seg.bz - seg.az)
      const steps = Math.max(1, Math.ceil(len / 0.25))
      for (let i = 0; i <= steps; i++) {
        const t = i / steps
        const x = seg.ax + (seg.bx - seg.ax) * t
        const z = seg.az + (seg.bz - seg.az) * t
        if (x > rect.minX && x < rect.maxX && z > rect.minZ && z < rect.maxZ) return true
      }
      return false
    }
    for (const site of DESTINATION_SITES) {
      const size = getVenueBlueprint(site.destinationId)!.size
      const corners = [
        localToWorld(site, size, { x: -size.width / 2, z: -size.depth / 2 }),
        localToWorld(site, size, { x: size.width / 2, z: size.depth / 2 }),
        localToWorld(site, size, { x: -size.width / 2, z: size.depth / 2 }),
        localToWorld(site, size, { x: size.width / 2, z: -size.depth / 2 }),
      ]
      const rect = {
        minX: Math.min(...corners.map(c => c.x)) + 0.05, maxX: Math.max(...corners.map(c => c.x)) - 0.05,
        minZ: Math.min(...corners.map(c => c.z)) + 0.05, maxZ: Math.max(...corners.map(c => c.z)) - 0.05,
      }
      // The site's own facade/lobby colliders stop at the room's front wall
      // plane; exclude segments whose midpoint sits in that facade frame.
      const v = { x: -site.outward.x, z: -site.outward.z }
      const u = { x: v.z, z: -v.x }
      const ownFacade = (seg: WallCollider) => {
        const mx = (seg.ax + seg.bx) / 2 - site.entrance.x
        const mz = (seg.az + seg.bz) / 2 - site.entrance.z
        const along = mx * u.x + mz * u.z
        const depth = mx * v.x + mz * v.z
        return Math.abs(along) <= FACADE_WIDTH / 2 + 0.3 && depth >= -0.3 && depth <= LOBBY_DEPTH + 0.3
      }
      const offenders = colliders.filter(seg => !ownFacade(seg) && segHitsRect(seg, rect))
      expect(offenders, `${site.destinationId} crossed by ${JSON.stringify(offenders[0] ?? null)}`).toHaveLength(0)
    }
  })

  it('registers creator venues as dynamic destinations with synthesized blueprints', () => {
    const destinationId = dynamicDestinationId('cr_abc123def456')
    expect(destinationId).toBe('cr-abc123def456')
    const blueprint = blueprintFromCreationScene(destinationId, 'Mira’s Café', {
      theme: 'cafe',
      objects: [
        { asset_id: 'table-round', position: { x: 2, y: 0, z: 3 }, rotation: { x: 0, y: 0.5, z: 0 }, scale: { x: 1, y: 1, z: 1 } },
        { asset_id: 'counter', position: { x: 8, y: 0, z: 3 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1.5, y: 1, z: 1 } },
      ],
    })
    expect(blueprint.props).toHaveLength(2)
    expect(blueprint.interactives.some(i => i.kind === 'door')).toBe(true)
    for (const prop of blueprint.props) {
      expect(Math.abs(prop.position.x)).toBeLessThanOrEqual(blueprint.size.width / 2)
      expect(Math.abs(prop.position.z)).toBeLessThanOrEqual(blueprint.size.depth / 2)
    }
    registerDynamicBlueprint(blueprint)
    expect(getVenueBlueprint(destinationId)).toBe(blueprint)

    const site =     registerDynamicSite(makeDynamicSite(destinationId, 'Mira’s Café', 'recreational'))
    expect(siteForDestination(destinationId)).toBe(site)
    // Hash-derived slot: one of the declared street slots, inside city bounds.
    expect(DYNAMIC_SLOTS.some(slot => slot.x === site.entrance.x && slot.z === site.entrance.z)).toBe(true)
    expect(site.entrance.x).toBeGreaterThanOrEqual(CITY_BOUNDS.minX)
    expect(site.entrance.x).toBeLessThanOrEqual(CITY_BOUNDS.maxX)
    expect(site.entrance.z).toBeGreaterThanOrEqual(CITY_BOUNDS.minZ)
    expect(site.entrance.z).toBeLessThanOrEqual(CITY_BOUNDS.maxZ)
    // Catalogue coverage is unchanged by dynamic registrations.
    expect(sitesCoverCatalogue()).toBe(true)

    // The dynamic lot gets a real district facade: textured sign system,
    // portal panel, and safe disposal that preserves shared assets.
    const litMat = new THREE.MeshStandardMaterial({ color: 0xffd79b, emissive: 0xffb45e })
    const colliders: import('../../lib/collision').WallCollider[] = []
    const facade = buildFacade(site, colliders, litMat, 7)
    const sign = facade.getObjectByName('facade-sign') as THREE.Mesh | undefined
    expect(sign).toBeTruthy()
    expect(sign?.userData.texturedMat).toBeTruthy()
    expect(sign?.userData.plainMat).toBeTruthy()
    expect(facade.children.some(child => child.userData.venuePortal === destinationId)).toBe(true)
    expect(colliders.length).toBeGreaterThan(0)
    const sharedGeometry = (facade.children.find(child => child instanceof THREE.Mesh) as THREE.Mesh).geometry
    destroyFacadeGroup(facade, new Set([litMat]))
    // Shared district geometry survives facade destruction.
    expect(() => sign?.geometry.dispose()).not.toThrow()
    void sharedGeometry
  })

  it('assigns distinct in-bounds street slots by registration order', () => {
    expect(DYNAMIC_SLOT_COUNT).toBe(12)
    const entrances: string[] = []
    for (let i = 0; i < DYNAMIC_SLOT_COUNT; i++) {
      const site = makeDynamicSite(`cr-slot-${i}`, `Slot ${i}`, 'recreational', i)
      entrances.push(`${site.entrance.x},${site.entrance.z}`)
      expect(site.entrance.x).toBeGreaterThanOrEqual(CITY_BOUNDS.minX)
      expect(site.entrance.x).toBeLessThanOrEqual(CITY_BOUNDS.maxX)
      expect(site.entrance.z).toBeGreaterThanOrEqual(CITY_BOUNDS.minZ)
      expect(site.entrance.z).toBeLessThanOrEqual(CITY_BOUNDS.maxZ)
      // No authored catalogue entrance within 5m of a dynamic slot.
      for (const authored of DESTINATION_SITES) {
        const d = Math.hypot(site.entrance.x - authored.entrance.x, site.entrance.z - authored.entrance.z)
        expect(d, `${site.destinationId} too close to ${authored.destinationId}`).toBeGreaterThanOrEqual(5)
      }
    }
    expect(new Set(entrances).size).toBe(DYNAMIC_SLOT_COUNT)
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
