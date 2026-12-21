import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  adaptiveSendIntervalMs,
  applyMultiplayerState,
  enterMultiplayer,
  fetchDestinationInstances,
  fetchMultiplayerSession,
  heartbeatMultiplayer,
  normalizeInstanceReport,
  normalizeMultiplayerHeartbeat,
  normalizeMultiplayerPosition,
  normalizeMultiplayerQuality,
  normalizeMultiplayerSession,
  normalizeMultiplayerStateResult,
} from './multiplayer'

const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

const sessionPayload = {
  session_id: 'pws_1',
  user_id: 'u1',
  epoch: 2,
  phase: 'active',
  destination_id: 'orvyne-museum',
  instance: { id: 'wi_1', kind: 'public', status: 'active', capacity: 8, population: 1, state_version: 2 },
  position: { x: 1, y: 0, z: 2 },
  sequence: { last_input: 3, acked: 3, state: 1 },
  state_version: 1,
  quality: {
    grade: 'good', score: 75, update_hz: 15, interpolation_delay_ms: 120,
    degraded: false, reliable_events: true, measured: true,
    latency_ms: 120, packet_loss: 0.01, jitter_ms: 20,
  },
  resumed_count: 1,
  expires_epoch: 1234.5,
  server_time: 1234,
  peers: [
    {
      user_id: 'u2', role: 'visitor', status: 'active', position: { x: 0, y: 0, z: 0 },
      quality_grade: 'excellent', sequence: 2, state_version: 2, joined_at: '2026-01-01T00:00:00Z',
    },
    { nonsense: true },
  ],
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('multiplayer session normalisation', () => {
  it('maps the server session payload and drops invalid peers', () => {
    const session = normalizeMultiplayerSession(sessionPayload)
    expect(session).toMatchObject({
      sessionId: 'pws_1',
      userId: 'u1',
      epoch: 2,
      phase: 'active',
      destinationId: 'orvyne-museum',
      resumedCount: 1,
      stateVersion: 1,
    })
    expect(session?.instance).toEqual({
      id: 'wi_1', kind: 'public', status: 'active', capacity: 8, population: 1, stateVersion: 2,
    })
    expect(session?.sequence).toEqual({ lastInput: 3, acked: 3, state: 1 })
    expect(session?.peers).toHaveLength(1)
    expect(session?.peers[0].userId).toBe('u2')
  })

  it('rejects payloads without identity and treats unknown phases as not active', () => {
    expect(normalizeMultiplayerSession(null)).toBeNull()
    expect(normalizeMultiplayerSession({ session_id: 'x' })).toBeNull()
    expect(normalizeMultiplayerSession({ ...sessionPayload, phase: 'teleporting' })?.phase).toBe('left')
  })

  it('clamps hostile quality values and defaults unknown fields', () => {
    const quality = normalizeMultiplayerQuality({
      grade: 'nonsense', update_hz: 999, interpolation_delay_ms: -5, score: 140, measured: 'yes',
    })
    expect(quality.grade).toBe('unknown')
    expect(quality.updateHz).toBe(30)
    expect(quality.interpolationDelayMs).toBe(0)
    expect(quality.score).toBe(100)
    expect(quality.measured).toBe(false)
    expect(quality.reliableEvents).toBe(true)
    expect(adaptiveSendIntervalMs(quality)).toBe(33)
    expect(adaptiveSendIntervalMs(normalizeMultiplayerQuality({ update_hz: 5 }))).toBe(200)
  })

  it('rejects non-finite positions', () => {
    expect(normalizeMultiplayerPosition({ x: Number.POSITIVE_INFINITY, y: 0, z: 0 })).toBeNull()
    expect(normalizeMultiplayerPosition({ x: 1, z: 2 })).toBeNull()
    expect(normalizeMultiplayerPosition({ x: 1, y: 2, z: 3, room: ' lounge ' })).toEqual({
      x: 1, y: 2, z: 3, room: 'lounge',
    })
  })

  it('surfaces reconciliation corrections and resync requests', () => {
    const heartbeat = normalizeMultiplayerHeartbeat({
      accepted: true,
      duplicate: false,
      epoch: 2,
      acked_sequence: 7,
      state_version: 3,
      quality: { grade: 'fair', update_hz: 10, measured: true },
      reconciliation: {
        authoritative_position: { x: 1, y: 0, z: 1 },
        acked_sequence: 7,
        state_sequence: 4,
        state_version: 3,
        correction: true,
        resync: true,
      },
      server_time: 99,
      expires_epoch: 199,
    })
    expect(heartbeat.reconciliation.correction).toBe(true)
    expect(heartbeat.reconciliation.resync).toBe(true)
    expect(heartbeat.reconciliation.ackedSequence).toBe(7)
    expect(heartbeat.quality.grade).toBe('fair')
  })

  it('normalises stale and version-mismatch state results', () => {
    const stale = normalizeMultiplayerStateResult({ accepted: false, reason: 'stale', server_sequence: 4 })
    expect(stale).toMatchObject({ accepted: false, reason: 'stale', sequence: 4, resync: false })
    const mismatch = normalizeMultiplayerStateResult({
      accepted: false, reason: 'version_mismatch', server_state_version: 9, resync: true,
    })
    expect(mismatch.stateVersion).toBe(9)
    expect(mismatch.resync).toBe(true)
  })

  it('normalises the destination instance report', () => {
    const report = normalizeInstanceReport({
      destination_id: 'orvyne-museum',
      instances: [
        { id: 'wi_1', kind: 'public', status: 'active', capacity: 8, population: 3, state_version: 2, available: 5, owner_id: null, gateway_id: 'gw1', created_at: '2026-01-01' },
        { id: '', capacity: 4 },
      ],
      total_capacity: 8,
      total_population: 3,
    })
    expect(report.instances).toHaveLength(1)
    expect(report.instances[0]).toMatchObject({ id: 'wi_1', available: 5, gatewayId: 'gw1' })
    expect(report.totalPopulation).toBe(3)
  })
})

describe('multiplayer gateway calls', () => {
  it('posts the enter command with the idempotency key and normalises the reply', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(sessionPayload))
    vi.stubGlobal('fetch', fetchMock)

    const session = await enterMultiplayer('orvyne-museum', {
      capacity: 8,
      position: { x: 1, z: 2 },
      idempotencyKey: 'key-1',
    })

    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/multiplayer/sessions/enter')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(JSON.parse(String(init.body))).toEqual({
      destination_id: 'orvyne-museum',
      kind: 'public',
      capacity: 8,
      position: { x: 1, z: 2 },
      idempotency_key: 'key-1',
    })
    expect(session.sessionId).toBe('pws_1')
  })

  it('maps quality fields when sending a heartbeat', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      accepted: true, acked_sequence: 2, quality: { grade: 'poor', update_hz: 5, measured: true },
    }))
    vi.stubGlobal('fetch', fetchMock)

    const heartbeat = await heartbeatMultiplayer({
      inputSequence: 2,
      quality: { latencyMs: 700, packetLoss: 0.3, jitterMs: 150 },
    })

    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(JSON.parse(String(init.body))).toEqual({
      input_sequence: 2,
      quality: { latency_ms: 700, packet_loss: 0.3, jitter_ms: 150 },
    })
    expect(heartbeat.quality.updateHz).toBe(5)
  })

  it('returns null for a missing resumable session instead of throwing', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'no multiplayer session' }, 404, 'Not Found')))
    await expect(fetchMultiplayerSession()).resolves.toBeNull()
  })

  it('sends authoritative state with its sequence and version', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ accepted: true, sequence: 3, state_version: 2 }))
    vi.stubGlobal('fetch', fetchMock)

    const result = await applyMultiplayerState({ lights: 'dim' }, { sequence: 3, stateVersion: 1 })
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(JSON.parse(String(init.body))).toEqual({ state: { lights: 'dim' }, sequence: 3, state_version: 1 })
    expect(result).toMatchObject({ accepted: true, sequence: 3, stateVersion: 2 })
  })

  it('fetches instance discovery for a destination', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      destination_id: 'orvyne-museum',
      instances: [{ id: 'wi_1', capacity: 8, population: 2, available: 6 }],
      total_capacity: 8,
      total_population: 2,
    }))
    vi.stubGlobal('fetch', fetchMock)

    const report = await fetchDestinationInstances('orvyne-museum')
    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/multiplayer/instances/orvyne-museum')
    expect(report.instances[0].id).toBe('wi_1')
    expect(report.totalCapacity).toBe(8)
  })
})
