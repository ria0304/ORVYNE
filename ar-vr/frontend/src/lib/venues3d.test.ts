import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { EDITOR_ASSETS } from './editor'
import { activityStationKey, buildVenueScene, buildVenueShellPreview, createAssetMesh, getVenueBlueprint, VENUE_BLUEPRINTS, VENUE_CELL_FRONT_GAP, VENUE_CELL_Y, venueCellPlacement, venueDestinationIds, venueEntryYaw, venueShellWorldColliders, venueSpawnYaw } from './venues3d'
import { activitiesForDestination } from './destinationActivities'
import { DESTINATIONS } from './worldDestinations'

const blueprintOf = (venue: (typeof VENUE_BLUEPRINTS)[number]) => venue

describe('venue blueprints', () => {
  it('defines one polished venue for every catalogue destination', () => {
    expect(VENUE_BLUEPRINTS).toHaveLength(DESTINATIONS.length)
    expect(new Set(venueDestinationIds()).size).toBe(DESTINATIONS.length)
    for (const destination of DESTINATIONS) {
      expect(getVenueBlueprint(destination.id), `missing venue for ${destination.id}`).toBeDefined()
    }
    for (const venue of VENUE_BLUEPRINTS) {
      expect(venue.size.width).toBeGreaterThan(10)
      expect(venue.size.depth).toBeGreaterThan(10)
      expect(venue.size.height).toBeGreaterThan(4)
      expect(Math.abs(venue.spawn.x)).toBeLessThan(venue.size.width / 2)
      expect(Math.abs(venue.spawn.z)).toBeLessThan(venue.size.depth / 2)
      expect(venue.props.length).toBeGreaterThanOrEqual(10)
      expect(venue.interactives.length).toBeGreaterThanOrEqual(4)
      expect(new Set(venue.interactives.map(entry => entry.key)).size).toBe(venue.interactives.length)
      expect(new Set(venue.props.map(entry => entry.assetId)).size).toBeGreaterThan(2)
      for (const entry of venue.interactives) {
        expect(entry.position.x).toBeGreaterThanOrEqual(-venue.size.width / 2)
        expect(entry.position.x).toBeLessThanOrEqual(venue.size.width / 2)
        expect(entry.position.z).toBeGreaterThanOrEqual(-venue.size.depth / 2)
        expect(entry.position.z).toBeLessThanOrEqual(venue.size.depth / 2)
      }
    }
  })

  it('exposes an interactive activity station for every catalogue activity in every venue', () => {
    for (const venue of VENUE_BLUEPRINTS) {
      const activities = activitiesForDestination(venue.destinationId)
      const stations = venue.interactives.filter(entry => entry.kind === 'activity')
      expect(activities.length, venue.destinationId).toBeGreaterThan(0)
      expect(stations, venue.destinationId).toHaveLength(activities.length)
      for (const activity of activities) {
        const station = stations.find(entry => entry.activityId === activity.id)
        expect(station, `${venue.destinationId}:${activity.id}`).toBeDefined()
        expect(station?.key).toBe(activityStationKey(activity.id))
        expect(station?.label).toBe(activity.label)
      }
    }
  })

  it('gives every destination a distinct name and description', () => {
    expect(new Set(VENUE_BLUEPRINTS.map(venue => venue.name)).size).toBe(VENUE_BLUEPRINTS.length)
    expect(new Set(VENUE_BLUEPRINTS.map(venue => venue.description)).size).toBe(VENUE_BLUEPRINTS.length)
  })

  it('spawns facing the room centre, not the entrance wall', () => {
    for (const venue of VENUE_BLUEPRINTS) {
      const yaw = venueSpawnYaw(venue)
      // Forward is (-sin yaw, -cos yaw); it must point from spawn toward centre.
      const fx = -Math.sin(yaw)
      const fz = -Math.cos(yaw)
      const dx = -venue.spawn.x
      const dz = -venue.spawn.z
      const length = Math.hypot(dx, dz)
      if (length === 0) continue
      const dot = (fx * dx + fz * dz) / length
      expect(dot, `${venue.destinationId} spawn heading`).toBeGreaterThan(0.99)
    }
    expect(venueSpawnYaw({ spawn: { x: 0, y: 0, z: 0 } })).toBe(0)
  })

  it('keeps part of the approach heading without losing the room', () => {
    const venue = getVenueBlueprint('orvyne-museum')!
    const centre = venueSpawnYaw(venue)
    expect(venueEntryYaw(venue)).toBe(centre)
    expect(venueEntryYaw(venue, centre)).toBeCloseTo(centre)
    const blended = venueEntryYaw(venue, centre + Math.PI / 2)
    // Partially turned toward the approach direction, still mostly facing in.
    const fx = -Math.sin(blended)
    const fz = -Math.cos(blended)
    const dx = -venue.spawn.x
    const dz = -venue.spawn.z
    const length = Math.hypot(dx, dz)
    expect((fx * dx + fz * dz) / length).toBeGreaterThan(0.7)
    // Wrapping: an approach heading a full turn on reads the same as centre.
    expect(venueEntryYaw(venue, centre + Math.PI * 2)).toBeCloseTo(centre)
  })

  it('resolves blueprints by destination id', () => {
    expect(getVenueBlueprint('orvyne-museum')?.name).toContain('Museum')
    expect(getVenueBlueprint('missing')).toBeUndefined()
  })

  it('gives the Velaris boutique interactive display cases', () => {
    const boutique = getVenueBlueprint('jewellery-district')!
    const cases = boutique.interactives.filter(item => item.service === 'velaris')
    expect(cases.length).toBeGreaterThanOrEqual(5)
    expect(cases.some(item => item.key === 'jewellery:vitrine-watches')).toBe(true)
    expect(new Set(cases.map(item => item.label)).size).toBe(cases.length)
    expect(boutique.description).toContain('Velaris')
  })
})

describe('venue cell placement at street entrances', () => {
  it('puts the front wall just behind the entrance pad for every venue', () => {
    const entrance = { x: 48, z: -24 }
    for (const venue of VENUE_BLUEPRINTS) {
      const cell = venueCellPlacement(entrance, venue.size)
      // Front wall (local +depth/2) sits VENUE_CELL_FRONT_GAP behind the pad…
      expect(cell.z + venue.size.depth / 2).toBeCloseTo(entrance.z - VENUE_CELL_FRONT_GAP)
      expect(cell.x).toBe(entrance.x)
      expect(cell.y).toBe(VENUE_CELL_Y)
      // …and the spawn lands just inside the threshold, facing the room.
      const spawnZ = cell.z + venue.spawn.z
      expect(spawnZ).toBeLessThan(entrance.z)
      expect(spawnZ).toBeGreaterThan(entrance.z - venue.size.depth)
    }
  })
})

describe('asset factory', () => {
  it('builds a visible mesh tree for every editor asset', () => {
    for (const asset of EDITOR_ASSETS) {
      const object = createAssetMesh(asset.id)
      expect(object.name).toBe(asset.id)
      let meshes = 0
      object.traverse(child => { if ((child as THREE.Mesh).isMesh) meshes += 1 })
      expect(meshes).toBeGreaterThan(0)
    }
  })

  it('uses a labelled stand-in for unknown assets', () => {
    const object = createAssetMesh('unknown-asset')
    expect(object.children.length).toBeGreaterThan(0)
  })
})

describe('venue build', () => {
  it('builds the shell, props, interactives and collision', () => {
    const venue = getVenueBlueprint('orvyne-museum')!
    const build = buildVenueScene(venue)
    expect(build.group.children.length).toBeGreaterThan(10)
    expect(build.colliders.length).toBeGreaterThan(4)
    expect(build.interactives.length).toBe(venue.interactives.length)
    build.dispose()
  })

  it('instances repeated props into one draw call per asset part', () => {
    const venue = getVenueBlueprint('orvyne-museum')!
    const columns = venue.props.filter(entry => entry.assetId === 'column-marble').length
    expect(columns).toBeGreaterThan(1)
    const build = buildVenueScene(venue)
    const instanced = build.group.children.filter(
      (child): child is THREE.InstancedMesh => (child as THREE.InstancedMesh).isInstancedMesh,
    )
    expect(instanced.length).toBeGreaterThan(0)
    const columnParts = instanced.filter(mesh => mesh.name.startsWith('column-marble:'))
    expect(columnParts.length).toBeGreaterThan(0)
    expect(columnParts[0].count).toBe(columns)
    build.dispose()
  })

  it('builds and disposes every venue with a clear spawn point', () => {
    for (const venue of VENUE_BLUEPRINTS) {
      const build = buildVenueScene(venue)
      expect(build.group.children.length, venue.destinationId).toBeGreaterThan(10)
      expect(build.colliders.length, venue.destinationId).toBeGreaterThan(4)
      expect(build.interactives, venue.destinationId).toHaveLength(venue.interactives.length)
      for (const collider of build.colliders) {
        if (collider.ax !== collider.bx || collider.az !== collider.bz) continue
        const distance = Math.hypot(collider.ax - venue.spawn.x, collider.az - venue.spawn.z)
        expect(distance, `${venue.destinationId} spawn is inside a prop collider`).toBeGreaterThan(0.3 + collider.r)
      }
      build.dispose()
      expect(build.group.children, `${venue.destinationId} dispose must detach children`).toHaveLength(0)
    }
  })

  it('renders the user layout alongside the venue', () => {
    const venue = getVenueBlueprint('furniture-market')!
    const build = buildVenueScene(venue, {
      customObjects: [{
        id: 'obj-1',
        assetId: 'sofa-modern',
        position: { x: 1, y: 0, z: 1 },
        rotation: { x: 0, y: 0, z: 0 },
        scale: { x: 1, y: 1, z: 1 },
      }],
    })
    expect(build.customMeshes).toHaveLength(1)
    expect(build.customMeshes[0].userData.customObjectId).toBe('obj-1')
    expect(build.customMeshes[0].userData.selectable).toBe(true)
    build.dispose()
  })

  it('connects every in-world service through a physical interactive', () => {
    const services = VENUE_BLUEPRINTS.flatMap(venue =>
      venue.interactives.filter(entry => entry.kind === 'service').map(entry => ({ venue, entry })),
    )
    expect(new Set(services.map(({ entry }) => entry.service))).toEqual(new Set(['wya', 'tryon', 'velaris', 'luna']))
    for (const { venue, entry } of services) {
      expect(entry.service, `${venue.destinationId}:${entry.key}`).toBeDefined()
    }
    const avenue = getVenueBlueprint('luxury-shopping-avenue')!
    const build = buildVenueScene(avenue)
    const wardrobe = build.interactives.find(handle => handle.key === 'avenue:wya-wardrobe')
    expect(wardrobe?.service).toBe('wya')
    build.dispose()
  })

  it('builds a shell-only approach preview for every destination and disposes it cleanly', () => {
    for (const venue of VENUE_BLUEPRINTS) {
      const preview = buildVenueShellPreview(blueprintOf(venue))
      expect(preview.group.name).toBe('venue-shell')
      expect(preview.group.children.length).toBeGreaterThan(5)
      expect(preview.colliders.length).toBeGreaterThanOrEqual(5)
      const placement = venueCellPlacement({ x: 10, z: 20 }, venue.size)
      expect(placement.x).toBe(10)
      expect(placement.y).toBe(VENUE_CELL_Y)
      expect(placement.z).toBeCloseTo(20 - venue.size.depth / 2 - VENUE_CELL_FRONT_GAP)
      preview.dispose()
      expect(preview.group.children).toHaveLength(0)
    }
  })

  it('places solid shell colliders at the street entrance with the gap open', () => {
    const venue = getVenueBlueprint('orvyne-museum')!
    const colliders = venueShellWorldColliders(venue, { x: 24, z: 40 })
    expect(colliders).toHaveLength(5)
    const placement = venueCellPlacement({ x: 24, z: 40 }, venue.size)
    // Front wall z equals the shell front; the two front segments stop at the 3.6 m gap.
    const front = colliders.filter(c => Math.abs(c.az - (placement.z + venue.size.depth / 2)) < 0.001)
    expect(front).toHaveLength(2)
    const gapEdges = front.flatMap(c => [c.ax, c.bx]).sort((a, b) => a - b)
    expect(gapEdges[1]).toBeCloseTo(24 - 1.8)
    expect(gapEdges[2]).toBeCloseTo(24 + 1.8)
  })

  it('applies interactive state without throwing', () => {
    const venue = getVenueBlueprint('wellness-centre')!
    const build = buildVenueScene(venue)
    build.interactives[0].applyState({ open: true, locked: false })
    build.interactives[1].applyState({ page: 1 })
    build.dispose()
  })
})
