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

  it('loads commission records, leaderboard and streak bonuses', async () => {
    api.mockResolvedValueOnce({ destination_id: 'orvyne-museum', history: [] })
      .mockResolvedValueOnce({ destination_id: 'orvyne-museum', leaderboard: [] })
      .mockResolvedValueOnce({ current_streak: 3, best_streak: 3, milestones: [], next_milestone: null })
      .mockResolvedValueOnce({ current_streak: 3, awarded_bonuses: [{ streak: 3, bonus_credits: 6 }], already_claimed_bonuses: [] })
    const gateway = createWorldGateway()
    expect(await gateway.loadCommissionHistory('orvyne-museum')).toMatchObject({ history: [] })
    expect(await gateway.loadCommissionLeaderboard('orvyne-museum')).toMatchObject({ leaderboard: [] })
    expect(await gateway.loadCommissionStreak()).toMatchObject({ current_streak: 3 })
    expect(await gateway.claimCommissionStreak()).toMatchObject({ awarded_bonuses: [{ streak: 3, bonus_credits: 6 }] })
    expect(api.mock.calls.map(call => call[0])).toEqual([
      '/api/world/destinations/orvyne-museum/commission/history',
      '/api/world/destinations/orvyne-museum/commission/leaderboard',
      '/api/world/commissions/streak',
      '/api/world/commissions/streak/claim',
    ])
    expect(api.mock.calls[3][1]).toMatchObject({ method: 'POST' })
  })

  it('loads and claims the daily explorer route', async () => {
    api.mockResolvedValueOnce({ target: 3, visited_count: 2, completed: false, reward_paid: false })
      .mockResolvedValueOnce({ target: 3, visited_count: 3, completed: true, reward_paid: true, awarded: true, replayed: false })
    const gateway = createWorldGateway()
    expect(await gateway.loadExplorerRoute()).toMatchObject({ visited_count: 2 })
    expect(await gateway.claimExplorerRoute()).toMatchObject({ awarded: true })
    expect(api.mock.calls.map(call => call[0])).toEqual([
      '/api/world/explorer-route',
      '/api/world/explorer-route/claim',
    ])
    expect(api.mock.calls[1][1]).toMatchObject({ method: 'POST' })
  })

  it('creates parties, invites, coordinates travel and arrives through the gateway', async () => {
    api.mockResolvedValueOnce({ party: { party_id: 'prty_1', leader_id: 'u1' } })
      .mockResolvedValueOnce({ invite: { invite_id: 'pinv_1', party_id: 'prty_1', invitee_id: 'u2' } })
      .mockResolvedValueOnce({ party: { party_id: 'prty_1', travel_id: 'ptrv_1', travel_state: 'gathering' } })
      .mockResolvedValueOnce({ party: { party_id: 'prty_1', travel_id: 'ptrv_1', travel_state: 'ready' } })
      .mockResolvedValueOnce({ arrived: true, already: false, party: { party_id: 'prty_1' }, world_session: { destination_id: 'orvyne-museum' } })
    const gateway = createWorldGateway()
    const party = await gateway.createParty('Lantern Walkers')
    const invite = await gateway.inviteToParty(party.party_id, 'u2')
    await gateway.proposePartyTravel('prty_1', 'orvyne-museum', 'interior')
    await gateway.setPartyTravelReady('prty_1', true, 'ptrv_1')
    const arrival = await gateway.arrivePartyTravel('prty_1', 'ptrv_1')
    expect(invite.invite_id).toBe('pinv_1')
    expect(arrival.arrived).toBe(true)
    expect(api.mock.calls.map(call => call[0])).toEqual([
      '/api/parties',
      '/api/parties/prty_1/invite',
      '/api/parties/prty_1/travel',
      '/api/parties/prty_1/travel/ready',
      '/api/parties/prty_1/travel/arrive',
    ])
    expect(JSON.parse((api.mock.calls[0][1] as { body: string }).body)).toEqual({ name: 'Lantern Walkers' })
    expect(JSON.parse((api.mock.calls[1][1] as { body: string }).body)).toEqual({ user_id: 'u2' })
    expect(JSON.parse((api.mock.calls[2][1] as { body: string }).body)).toEqual({ destination_id: 'orvyne-museum', destination_kind: 'interior' })
    expect(JSON.parse((api.mock.calls[3][1] as { body: string }).body)).toEqual({ ready: true, travel_id: 'ptrv_1' })
    expect(JSON.parse((api.mock.calls[4][1] as { body: string }).body)).toEqual({ travel_id: 'ptrv_1' })
  })

  it('propagates gateway failures instead of inventing a result', async () => {
    api.mockRejectedValueOnce(new Error('401 Unauthorized'))
    await expect(createWorldGateway().enterDestination('x', 'interior')).rejects.toThrow(/401/)
  })
})
