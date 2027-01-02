import { afterEach, describe, expect, it, vi } from 'vitest'
import { interactWorldObject, listWorldObjects } from './worldObjectsApi'

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, statusText: 'OK', headers: { 'Content-Type': 'application/json' } })

describe('world objects gateway client', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('lists only the requested location and defaults to an empty list', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      objects: [{ object_key: 'museum:door', location_id: 'museum', kind: 'door', state: { open: true } }],
    }))
    vi.stubGlobal('fetch', fetchMock)
    const rows = await listWorldObjects('museum')
    expect(rows).toHaveLength(1)
    expect(rows[0].state).toEqual({ open: true })
    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/objects?location_id=museum')

    fetchMock.mockResolvedValueOnce(jsonResponse({ objects: null }))
    expect(await listWorldObjects()).toEqual([])
  })

  it('sends the gateway action and returns the authoritative state', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      object_key: 'museum:gallery-light',
      location_id: 'museum',
      kind: 'streetlight',
      state: { on: false },
      interaction_count: 1,
    }))
    vi.stubGlobal('fetch', fetchMock)

    const row = await interactWorldObject({
      object_key: 'museum:gallery-light', kind: 'streetlight', action: 'toggle', location_id: 'museum',
    })
    expect(row.state).toEqual({ on: false })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toMatchObject({
      object_key: 'museum:gallery-light', kind: 'streetlight', action: 'toggle', location_id: 'museum',
    })
  })

  it('surfaces gateway failures instead of faking success', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Unsupported action' }, 422)))
    await expect(interactWorldObject({
      object_key: 'museum:door', kind: 'door', action: 'explode', location_id: 'museum',
    })).rejects.toThrow(/Unsupported action/)
  })
})
