import { afterEach, describe, expect, it, vi } from 'vitest'
import { listCityBuildings } from './cityBuildingsApi'

const jsonResponse = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, statusText: 'OK', headers: { 'Content-Type': 'application/json' } })

describe('city buildings gateway client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('fetches the unfiltered buildings collection', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      buildings: [{ building_id: 'b1', metadata: { x: 1, z: 2 } }],
    }))
    vi.stubGlobal('fetch', fetchMock)

    const buildings = await listCityBuildings()
    expect(buildings).toHaveLength(1)
    expect(buildings[0].building_id).toBe('b1')
    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/city/buildings')
    expect(fetchMock.mock.calls[0][0]).not.toContain('?')
  })

  it('encodes filters and defaults a missing collection to []', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ buildings: [] }))
      .mockResolvedValueOnce(jsonResponse({}))
    vi.stubGlobal('fetch', fetchMock)

    await listCityBuildings({ districtId: 'district:orvyne-lane', status: 'operational' })
    const url = String(fetchMock.mock.calls[0][0])
    expect(url).toContain('district_id=district%3Aorvyne-lane')
    expect(url).toContain('status=operational')

    expect(await listCityBuildings()).toEqual([])
  })

  it('propagates gateway errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'boom' }), { status: 500, headers: { 'Content-Type': 'application/json' } }),
    ))
    await expect(listCityBuildings()).rejects.toThrow(/boom/)
  })
})
