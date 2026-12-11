import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { EDITOR_ASSETS } from './editor'
import { buildVenueScene, createAssetMesh, getVenueBlueprint, VENUE_BLUEPRINTS, venueDestinationIds } from './venues3d'

describe('venue blueprints', () => {
  it('defines three polished venues with unique destinations', () => {
    expect(VENUE_BLUEPRINTS).toHaveLength(3)
    expect(new Set(venueDestinationIds()).size).toBe(3)
    for (const venue of VENUE_BLUEPRINTS) {
      expect(venue.size.width).toBeGreaterThan(10)
      expect(venue.size.depth).toBeGreaterThan(10)
      expect(venue.size.height).toBeGreaterThan(4)
      expect(Math.abs(venue.spawn.x)).toBeLessThan(venue.size.width / 2)
      expect(Math.abs(venue.spawn.z)).toBeLessThan(venue.size.depth / 2)
      expect(venue.props.length).toBeGreaterThanOrEqual(10)
      expect(venue.interactives.length).toBeGreaterThanOrEqual(4)
      expect(new Set(venue.interactives.map(entry => entry.key)).size).toBe(venue.interactives.length)
    }
  })

  it('resolves blueprints by destination id', () => {
    expect(getVenueBlueprint('orvyne-museum')?.name).toContain('Museum')
    expect(getVenueBlueprint('missing')).toBeUndefined()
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

  it('applies interactive state without throwing', () => {
    const venue = getVenueBlueprint('wellness-centre')!
    const build = buildVenueScene(venue)
    build.interactives[0].applyState({ open: true, locked: false })
    build.interactives[1].applyState({ page: 1 })
    build.dispose()
  })
})
