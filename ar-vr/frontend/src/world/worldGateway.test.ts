import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.fn()
vi.mock('../lib/api', () => ({ api: (...args: unknown[]) => api(...args) }))

import { createWorldGateway } from './worldGateway'

describe('world gateway adapter', () => {
  beforeEach(() => api.mockReset())

  it('sends object interactions with the destination as location', async () => {
    api.mockResolvedValue({ state: { open: true }, action: 'open' })
    const gateway = createWorldGateway()
    const result = await gateway.interact({ objectKey: 'venue:museum:door', kind: 'door', action: 'open' }, 'orvyne-museum')
    expect(api).toHaveBeenCalledWith('/api/world/objects/interact', expect.objectContaining({ method: 'POST' }))
    const body = JSON.parse((api.mock.calls[0][1] as { body: string }).body)
    expect(body).toMatchObject({ object_key: 'venue:museum:door', kind: 'door', action: 'open', location_id: 'orvyne-museum' })
    expect(result).toEqual({ state: { open: true }, message: 'door: open', changed: true })
  })

  it('shares object state in public destinations but never at home or in a studio', async () => {
    api.mockResolvedValue({ state: {} })
    const gateway = createWorldGateway()
    await gateway.interact({ objectKey: 'venue:bench', kind: 'bench', action: 'sit' }, 'waterfront-residences')
    await gateway.interact({ objectKey: 'home:door', kind: 'door', action: 'open' }, 'orvyne-home')
    await gateway.interact({ objectKey: 'studio:light', kind: 'streetlight', action: 'toggle' }, 'studio:abc')
    const bodies = api.mock.calls.map(call => JSON.parse((call[1] as { body: string }).body))
    expect(bodies[0].shared).toBe(true)
    expect(bodies[1].shared).toBe(false)
    expect(bodies[2].shared).toBe(false)
  })

  it('marks inspect as non-changing and keeps a server message', async () => {
    api.mockResolvedValue({ state: { locked: false }, message: 'Door inspected' })
    const result = await createWorldGateway().interact({ objectKey: 'k', kind: 'door', action: 'inspect' }, null)
    expect(result).toEqual({ state: { locked: false }, message: 'Door inspected', changed: false })
    expect(JSON.parse((api.mock.calls[0][1] as { body: string }).body).location_id).toBe('home')
  })

  it('records destination entry, exit and progression through the gateway', async () => {
    api.mockResolvedValue({})
    const gateway = createWorldGateway()
    await gateway.enterDestination('orvyne-museum', 'interior')
    await gateway.exitDestination('orvyne-museum')
    await gateway.sendProgression({ eventKind: 'destination_visited', dedupeKey: 'destination_visited:we_1', destinationId: 'orvyne-museum', destinationKind: 'interior', activityId: 'destination-explored' })
    expect(api.mock.calls[0][0]).toBe('/api/world/sessions/enter')
    expect(JSON.parse((api.mock.calls[0][1] as { body: string }).body)).toEqual({ destination_id: 'orvyne-museum', destination_kind: 'interior', category: 'recreational' })
    expect(api.mock.calls[1][0]).toBe('/api/world/sessions/exit')
    expect(api.mock.calls[2][0]).toBe('/api/world/journey/advance')
    expect(JSON.parse((api.mock.calls[2][1] as { body: string }).body)).toMatchObject({ event_kind: 'destination_visited', source_event: 'destination_visited:we_1', destination_id: 'orvyne-museum', destination_kind: 'interior' })
  })

  it('loads journey and sessions', async () => {
    api.mockResolvedValueOnce({ stages: [], done: 0, total: 6, percent: 0, next: null })
      .mockResolvedValueOnce({ sessions: [], active: null })
    const gateway = createWorldGateway()
    expect(await gateway.loadJourney()).toMatchObject({ total: 6 })
    expect(await gateway.loadSessions()).toEqual({ sessions: [], active: null })
    expect(api.mock.calls.map(call => call[0])).toEqual(['/api/world/journey', '/api/world/sessions'])
  })

  it('loads, starts and answers destination commissions through the gateway', async () => {
    api.mockResolvedValueOnce({ commission_id: 'orvyne-museum:0', status: 'available' })
      .mockResolvedValueOnce({ commission_id: 'orvyne-museum:0', status: 'active' })
      .mockResolvedValueOnce({ commission: { commission_id: 'orvyne-museum:0', status: 'active' }, outcome: 'correct' })
    const gateway = createWorldGateway()
    await gateway.loadCommission('orvyne-museum')
    await gateway.startCommission('orvyne-museum')
    await gateway.answerCommission('orvyne-museum', 'orvyne-museum:0', 0, 'b')
    expect(api.mock.calls.map(call => call[0])).toEqual([
      '/api/world/destinations/orvyne-museum/commission',
      '/api/world/destinations/orvyne-museum/commission/start',
      '/api/world/destinations/orvyne-museum/commission/answer',
    ])
    expect(api.mock.calls[1][1]).toMatchObject({ method: 'POST' })
    expect(JSON.parse((api.mock.calls[2][1] as { body: string }).body)).toEqual({
      commission_id: 'orvyne-museum:0',
      round_index: 0,
      choice_id: 'b',
    })
  })

  it('propagates gateway failures instead of inventing a result', async () => {
    api.mockRejectedValueOnce(new Error('401 Unauthorized'))
    await expect(createWorldGateway().enterDestination('x', 'interior')).rejects.toThrow(/401/)
  })
})
