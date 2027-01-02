import { describe, expect, it, vi } from 'vitest'
import type { CityBuildingDTO } from '../net/cityBuildingsApi'
import {
  BUILDING_WALL_HALF_THICKNESS,
  CITY_BUILDING_EVENT,
  buildingRenderDescriptor,
  buildingWallColliders,
  createCityBuildingLayer,
  diffBuildings,
  hashBuildingId,
  normalizeCityBuilding,
  normalizeCityBuildings,
  worldEventType,
  type PlacedCityBuilding,
} from './cityBuildingLayer'

function dto(overrides: Partial<CityBuildingDTO> = {}): CityBuildingDTO {
  return {
    building_id: 'city-building:1',
    district_id: 'district:orvyne-lane',
    destination_id: 'orvyne-lane',
    name: 'Workshop',
    building_type: 'commercial',
    level: 1,
    status: 'operational',
    completed_day: 3,
    metadata: {
      x: 10,
      z: -20,
      rotation: 0,
      asset_key: 'commercial-2f',
      geometry_revision: 1,
      footprint: { width: 10, depth: 8, floors: 2, height: 6.8, collision_radius: 7 },
    },
    ...overrides,
  }
}

function placed(id = 'b1', overrides: Partial<PlacedCityBuilding> = {}): PlacedCityBuilding {
  const building = normalizeCityBuilding(dto({ building_id: id }))!
  return { ...building, ...overrides }
}

const closeTo = (actual: number, expected: number) =>
  expect(actual).toBeCloseTo(expected, 6)

describe('normalizeCityBuilding', () => {
  it('maps a complete gateway row into a placed building', () => {
    const b = normalizeCityBuilding(dto())!
    expect(b).not.toBeNull()
    expect(b.id).toBe('city-building:1')
    expect(b.x).toBe(10)
    expect(b.z).toBe(-20)
    expect(b.kind).toBe('commercial')
    expect(b.solid).toBe(true)
    expect(b.assetKey).toBe('commercial-2f')
    expect(b.geometryRevision).toBe(1)
    expect(b.completedDay).toBe(3)
    expect(b.footprint).toMatchObject({ width: 10, depth: 8, floors: 2, height: 6.8, collisionRadius: 7 })
  })

  it('returns null for rows without usable geometry (including seed venues)', () => {
    expect(normalizeCityBuilding(dto({ metadata: { seed: true } }))).toBeNull()
    expect(normalizeCityBuilding(dto({ metadata: {} }))).toBeNull()
    expect(normalizeCityBuilding(dto({ metadata: { x: 1 } }))).toBeNull()
    expect(normalizeCityBuilding(dto({ metadata: { x: 'bad', z: 2 } }))).toBeNull()
    expect(normalizeCityBuilding(dto({ metadata: { x: 9999, z: 0 } }))).toBeNull()
    expect(normalizeCityBuilding(null)).toBeNull()
    expect(normalizeCityBuilding(dto({ building_id: '' }))).toBeNull()
  })

  it('applies safe defaults and normalises rotation', () => {
    const b = normalizeCityBuilding(dto({
      building_type: 'civic',
      metadata: { x: 0, z: 0, rotation: Math.PI * 3 },
    }))!
    expect(b.rotation).toBeCloseTo(Math.PI, 6)
    expect(b.footprint.width).toBeGreaterThan(0)
    expect(b.footprint.floors).toBe(1)
    expect(b.assetKey).toBe('civic-1f')
    expect(b.geometryRevision).toBe(1)
  })

  it('marks ruined/closed buildings non-solid but keeps them placed', () => {
    const damaged = normalizeCityBuilding(dto({ status: 'damaged' }))!
    expect(damaged.solid).toBe(false)
    expect(buildingWallColliders(damaged)).toEqual([])
  })

  it('drops demolished buildings entirely', () => {
    expect(normalizeCityBuilding(dto({ status: 'demolished' }))).toBeNull()
    expect(normalizeCityBuilding(dto({ status: 'removed' }))).toBeNull()
  })

  it('normalizes a collection and skips unpositioned rows', () => {
    const list = normalizeCityBuildings([
      dto({ building_id: 'z' }),
      dto({ building_id: 'a' }),
      dto({ building_id: 'seed', metadata: { seed: true } }),
    ])
    expect(list.map(b => b.id)).toEqual(['a', 'z'])
  })
})

describe('colliders and render descriptors', () => {
  it('builds a rotated closed perimeter of four wall segments', () => {
    const b = normalizeCityBuilding(dto({
      metadata: { x: 0, z: 0, rotation: 0, footprint: { width: 10, depth: 8 } },
    }))!
    const walls = buildingWallColliders(b)
    expect(walls).toHaveLength(4)
    expect(walls.every(w => w.r === BUILDING_WALL_HALF_THICKNESS && w.buildingId === b.id)).toBe(true)
    expect(walls[0]).toMatchObject({ ax: -5, az: -4, bx: 5, bz: -4 })
    expect(walls[1]).toMatchObject({ ax: 5, az: -4, bx: 5, bz: 4 })
    expect(walls[2]).toMatchObject({ ax: 5, az: 4, bx: -5, bz: 4 })
    expect(walls[3]).toMatchObject({ ax: -5, az: 4, bx: -5, bz: -4 })
  })

  it('rotates corners with the building yaw', () => {
    const b = normalizeCityBuilding(dto({
      metadata: { x: 0, z: 0, rotation: Math.PI / 2, footprint: { width: 10, depth: 8 } },
    }))!
    const walls = buildingWallColliders(b)
    // Local (-5,-4)->(5,-4) rotates to (-4,5)->(-4,-5).
    closeTo(walls[0].ax, -4); closeTo(walls[0].az, 5)
    closeTo(walls[0].bx, -4); closeTo(walls[0].bz, -5)
  })

  it('emits a render descriptor with size, height and stable tint', () => {
    const b = placed('tint-id')
    const descriptor = buildingRenderDescriptor(b)
    expect(descriptor.position).toEqual({ x: b.x, y: 0, z: b.z })
    expect(descriptor.width).toBe(b.footprint.width)
    expect(descriptor.height).toBe(b.footprint.height)
    expect(descriptor.tintSeed).toBe(hashBuildingId('tint-id'))
    expect(Number.isInteger(descriptor.tintSeed)).toBe(true)
  })
})

describe('diffBuildings', () => {
  it('classifies added, updated, removed and unchanged ids', () => {
    const before = [placed('a'), placed('b'), placed('c')]
    const updatedB = { ...placed('b'), x: 99 }
    const after = [placed('a'), updatedB, placed('d')]
    const diff = diffBuildings(before, after)
    expect(diff.added).toEqual(['d'])
    expect(diff.updated).toEqual(['b'])
    expect(diff.removed).toEqual(['c'])
    expect(diff.unchanged).toEqual(['a'])
  })
})

describe('worldEventType', () => {
  it('reads relay notices and raw event envelopes', () => {
    expect(worldEventType({ type: 'world_event', event: CITY_BUILDING_EVENT, day: 4 })).toBe(CITY_BUILDING_EVENT)
    expect(worldEventType({ event_type: 'city.building_completed' })).toBe(CITY_BUILDING_EVENT)
    expect(worldEventType('city.building_completed')).toBe(CITY_BUILDING_EVENT)
    expect(worldEventType({ type: 'world_event', event: 'other' })).toBe('other')
    expect(worldEventType(null)).toBeNull()
    expect(worldEventType({})).toBeNull()
  })
})

describe('city building layer store', () => {
  it('reconciles a snapshot, skips seed rows and caches derived arrays', () => {
    const layer = createCityBuildingLayer()
    const result = layer.applySnapshot([
      dto({ building_id: 'a' }),
      dto({ building_id: 'seed', metadata: { seed: true } }),
    ])
    expect(result.added).toEqual(['a'])
    expect(result.skipped).toBe(1)
    expect(result.total).toBe(2)
    expect(layer.size).toBe(1)

    const colliders = layer.colliders()
    expect(colliders).toHaveLength(4)
    expect(layer.colliders()).toBe(colliders)
    expect(layer.renderDescriptors()).toHaveLength(1)

    const same = layer.applySnapshot([dto({ building_id: 'a' })])
    expect(same.added).toEqual([])
    expect(same.updated).toEqual([])
    expect(layer.colliders()).toBe(colliders)

    const changed = layer.applySnapshot([
      dto({ building_id: 'a' }),
      dto({ building_id: 'b', metadata: { x: 30, z: 30 } }),
    ])
    expect(changed.added).toEqual(['b'])
    expect(layer.colliders()).not.toBe(colliders)
    expect(layer.colliders()).toHaveLength(8)
  })

  it('removes missing ids only on full snapshots, not upsertMany', () => {
    const layer = createCityBuildingLayer()
    layer.applySnapshot([dto({ building_id: 'a' }), dto({ building_id: 'b' })])

    const upsertResult = layer.upsertMany([dto({ building_id: 'c' })])
    expect(upsertResult.added).toEqual(['c'])
    expect(upsertResult.removed).toEqual([])
    expect(layer.size).toBe(3)

    layer.applySnapshot([dto({ building_id: 'a' })])
    expect(layer.size).toBe(1)
    expect(layer.get('b')).toBeUndefined()
  })

  it('upserts and removes individual buildings with revision bumps', () => {
    const layer = createCityBuildingLayer()
    expect(layer.upsert(placed('x'))).toBe('added')
    const revisionAfterAdd = layer.revision
    expect(layer.upsert(placed('x'))).toBe('unchanged')
    expect(layer.revision).toBe(revisionAfterAdd)
    expect(layer.upsert({ ...placed('x'), z: 500 })).toBe('updated')
    expect(layer.revision).toBeGreaterThan(revisionAfterAdd)
    expect(layer.remove('x')).toBe(true)
    expect(layer.remove('x')).toBe(false)
    expect(layer.size).toBe(0)
  })

  it('notifies subscribers and supports unsubscribe', () => {
    const layer = createCityBuildingLayer()
    const listener = vi.fn()
    const unsubscribe = layer.subscribe(listener)
    layer.upsert(placed('n1'))
    expect(listener).toHaveBeenCalledTimes(1)
    unsubscribe()
    layer.upsert(placed('n2'))
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('refreshes through the gateway and coalesces concurrent calls', async () => {
    const fetchBuildings = vi.fn().mockResolvedValue([dto({ building_id: 'r1' })])
    const layer = createCityBuildingLayer({ fetchBuildings })

    const [first, second] = await Promise.all([layer.refresh(), layer.refresh()])
    expect(fetchBuildings).toHaveBeenCalledTimes(1)
    expect(first.map(b => b.id)).toEqual(['r1'])
    expect(second.map(b => b.id)).toEqual(['r1'])
    expect(layer.loading).toBe(false)
    expect(layer.error).toBeNull()
  })

  it('keeps stale data and records the error when refresh fails', async () => {
    const fetchBuildings = vi.fn()
      .mockResolvedValueOnce([dto({ building_id: 'keep' })])
      .mockRejectedValueOnce(new Error('network down'))
    const layer = createCityBuildingLayer({ fetchBuildings })

    await layer.refresh()
    expect(layer.size).toBe(1)
    const result = await layer.refresh()
    expect(result.map(b => b.id)).toEqual(['keep'])
    expect(layer.size).toBe(1)
    expect(layer.error?.message).toMatch(/network down/)
  })

  it('refetches when a building-completed notice arrives and ignores others', async () => {
    const fetchBuildings = vi.fn().mockResolvedValue([dto({ building_id: 'live' })])
    const layer = createCityBuildingLayer({ fetchBuildings })

    expect(layer.handleWorldEvent({ type: 'world_event', event: 'npc.migration.advanced' })).toBe(false)
    expect(fetchBuildings).not.toHaveBeenCalled()

    expect(layer.handleWorldEvent({ type: 'world_event', event: CITY_BUILDING_EVENT })).toBe(true)
    await vi.waitFor(() => expect(layer.size).toBe(1))
    expect(fetchBuildings).toHaveBeenCalledTimes(1)
  })

  it('refetches on building lifecycle notices too', async () => {
    const fetchBuildings = vi.fn().mockResolvedValue([dto({ building_id: 'after-demolish' })])
    const layer = createCityBuildingLayer({ fetchBuildings })
    expect(layer.handleWorldEvent({ event: 'city.building_demolished' })).toBe(true)
    await vi.waitFor(() => expect(layer.size).toBe(1))
    expect(fetchBuildings).toHaveBeenCalledTimes(1)
  })

  it('coalesces a notice that arrives while a refresh is in flight', async () => {
    let resolveFirst: (rows: CityBuildingDTO[]) => void = () => {}
    const pending = new Promise<CityBuildingDTO[]>(resolve => { resolveFirst = resolve })
    const fetchBuildings = vi.fn(() => pending)
    const layer = createCityBuildingLayer({ fetchBuildings })

    const refresh = layer.refresh()
    expect(layer.handleWorldEvent({ event: CITY_BUILDING_EVENT })).toBe(true)
    expect(fetchBuildings).toHaveBeenCalledTimes(1)

    resolveFirst([dto({ building_id: 'queued' })])
    await refresh
    await vi.waitFor(() => expect(fetchBuildings).toHaveBeenCalledTimes(2))
    await vi.waitFor(() => expect(layer.size).toBe(1))
  })
})
