import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  IDLE_MULTIPLAYER_STATE,
  MultiplayerSessionController,
  type MultiplayerSessionState,
} from './multiplayerSession'

const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

const sessionPayload = (destinationId = 'orvyne-lane', overrides: Record<string, unknown> = {}) => ({
  session_id: 'pws_1',
  user_id: 'u1',
  epoch: 2,
  phase: 'active',
  destination_id: destinationId,
  instance: { id: 'wi_1', kind: 'public', status: 'active', capacity: 8, population: 2, state_version: 2 },
  position: { x: 0, y: 0, z: 9 },
  sequence: { last_input: 4, acked: 4, state: 1 },
  state_version: 1,
  quality: { grade: 'good', score: 75, update_hz: 15, interpolation_delay_ms: 120, degraded: false, reliable_events: true, measured: true, latency_ms: 40, packet_loss: 0, jitter_ms: 5 },
  resumed_count: 0,
  expires_epoch: 1234.5,
  server_time: 1234,
  peers: [
    { user_id: 'u2', role: 'visitor', status: 'active', position: { x: 1, y: 0, z: 2 }, quality_grade: 'good', sequence: 2, state_version: 1, joined_at: '2026-01-01T00:00:00Z' },
  ],
  ...overrides,
})

const heartbeatPayload = (overrides: Record<string, unknown> = {}) => ({
  accepted: true,
  duplicate: false,
  epoch: 2,
  acked_sequence: 1,
  state_version: 1,
  quality: { grade: 'excellent', score: 95, update_hz: 20, interpolation_delay_ms: 100, degraded: false, reliable_events: true, measured: true, latency_ms: 12, packet_loss: 0, jitter_ms: 1 },
  reconciliation: { authoritative_position: { x: 0, y: 0, z: 9 }, acked_sequence: 1, state_sequence: 1, state_version: 1, correction: false, resync: false },
  server_time: 1234,
  expires_epoch: 1354,
  ...overrides,
})

interface Call { path: string; body: Record<string, unknown> | null }

function installFetch(handler: (call: Call) => Response) {
  const calls: Call[] = []
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const path = new URL(url, 'http://localhost').pathname
    const body = init?.body ? JSON.parse(String(init.body)) as Record<string, unknown> : null
    const call = { path, body }
    calls.push(call)
    return handler(call)
  })
  vi.stubGlobal('fetch', fetchMock)
  return calls
}

const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms))
const pathEnding = (call: Call, suffix: string) => call.path.endsWith(suffix)

const controllers: MultiplayerSessionController[] = []
function track(controller: MultiplayerSessionController): MultiplayerSessionController {
  controllers.push(controller)
  return controller
}

afterEach(() => {
  for (const controller of controllers.splice(0)) controller.stop()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('MultiplayerSessionController', () => {
  it('adopts an existing session for the same destination instead of entering again', async () => {
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse(sessionPayload())
      if (pathEnding(call, '/sessions/heartbeat')) return jsonResponse(heartbeatPayload())
      if (pathEnding(call, '/sessions/leave')) return jsonResponse({ left: true, reason: 'left' })
      return jsonResponse({ detail: 'unexpected' }, 500)
    })
    const states: MultiplayerSessionState[] = []
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 1, z: 2, yaw: 0.5 }),
      onState: state => states.push(state),
      heartbeatMs: 5000,
    }))

    await controller.start()

    expect(calls.some(call => pathEnding(call, '/sessions/enter'))).toBe(false)
    expect(calls.some(call => pathEnding(call, '/sessions/heartbeat'))).toBe(true)
    const last = states[states.length - 1]
    expect(last).toMatchObject({
      phase: 'active',
      destinationId: 'orvyne-lane',
      instanceId: 'wi_1',
      population: 2,
      note: '',
    })
    expect(last.peers.map(peer => peer.userId)).toEqual(['u2'])
    // Resumed input numbering continues after the server's acknowledged sequence.
    const beat = calls.find(call => pathEnding(call, '/sessions/heartbeat'))
    expect(beat?.body?.input_sequence).toBe(5)
    expect(beat?.body?.position).toEqual({ x: 1, y: 0, z: 2, yaw: 0.5 })
  })

  it('enters an instance when none exists, beats with monotonic input, reports measured quality and leaves on stop', async () => {
    let heartbeats = 0
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse({ detail: 'no multiplayer session' }, 404, 'Not Found')
      if (pathEnding(call, '/sessions/enter')) return jsonResponse(sessionPayload('orvyne-museum'))
      if (pathEnding(call, '/sessions/heartbeat')) {
        heartbeats += 1
        return jsonResponse(heartbeatPayload({ acked_sequence: heartbeats }))
      }
      if (pathEnding(call, '/sessions/leave')) return jsonResponse({ left: true, reason: 'left' })
      return jsonResponse({ detail: 'unexpected' }, 500)
    })
    let position = { x: 3, z: -4, yaw: 1.25 }
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-museum',
      getPosition: () => position,
      heartbeatMs: 20,
    }))

    await controller.start()
    await sleep(70)
    position = { x: 3.5, z: -4.5, yaw: 1.5 }
    await sleep(50)

    const enter = calls.find(call => pathEnding(call, '/sessions/enter'))
    expect(enter?.body).toMatchObject({ destination_id: 'orvyne-museum', kind: 'public', position: { x: 3, y: 0, z: -4, yaw: 1.25 } })
    const beats = calls.filter(call => pathEnding(call, '/sessions/heartbeat'))
    expect(beats.length).toBeGreaterThanOrEqual(2)
    const sequences = beats.map(call => Number(call.body?.input_sequence))
    expect(sequences).toEqual([...sequences].sort((a, b) => a - b))
    expect(new Set(sequences).size).toBe(sequences.length)
    // The second beat measures the first round-trip and sends it as latency.
    const quality = beats[1].body?.quality as { latency_ms: number; packet_loss: number; jitter_ms: number }
    expect(quality.latency_ms).toBeGreaterThanOrEqual(0)
    expect(quality.packet_loss).toBe(0)
    expect(quality.jitter_ms).toBeGreaterThanOrEqual(0)
    expect(beats[beats.length - 1].body?.position).toEqual({ x: 3.5, y: 0, z: -4.5, yaw: 1.5 })

    controller.stop()
    await sleep(10)
    const leave = calls.find(call => pathEnding(call, '/sessions/leave'))
    expect(leave?.body).toEqual({ reason: 'left' })
  })

  it('corrects the local player when the server reconciles the position', async () => {
    let beats = 0
    installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse({'detail': 'none'}, 404, 'Not Found')
      if (pathEnding(call, '/sessions/enter')) return jsonResponse(sessionPayload())
      if (pathEnding(call, '/sessions/heartbeat')) {
        beats += 1
        return jsonResponse(heartbeatPayload({
          reconciliation: {
            authoritative_position: { x: 0, y: 0, z: 9 },
            acked_sequence: beats, state_sequence: 1, state_version: 1, correction: true, resync: true,
          },
        }))
      }
      return jsonResponse({ left: true }, 200)
    })
    const corrected: Array<{ x: number; z: number; yaw?: number }> = []
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 200, z: 200, yaw: 0 }),
      onResync: position => corrected.push({ x: position.x, z: position.z, yaw: position.yaw }),
      heartbeatMs: 5000,
    }))

    await controller.start()
    await controller.onOnline()

    expect(corrected).toEqual([{ x: 0, z: 9, yaw: undefined }])
  })

  it('re-enters when a heartbeat reports the session expired', async () => {
    let enters = 0
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse({ detail: 'none' }, 404, 'Not Found')
      if (pathEnding(call, '/sessions/enter')) {
        enters += 1
        return jsonResponse(sessionPayload('orvyne-lane', { session_id: `pws_${enters}` }))
      }
      if (pathEnding(call, '/sessions/heartbeat')) {
        if (calls.filter(c => pathEnding(c, '/sessions/heartbeat')).length === 1) {
          return jsonResponse({ detail: 'session expired' }, 410, 'Gone')
        }
        return jsonResponse(heartbeatPayload())
      }
      return jsonResponse({ left: true, reason: 'left' })
    })
    const states: MultiplayerSessionState[] = []
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 0, z: 9, yaw: 0 }),
      onState: state => states.push(state),
      heartbeatMs: 5000,
    }))

    await controller.start()
    await controller.onOnline()

    expect(enters).toBe(2)
    expect(states[states.length - 1].phase).toBe('active')
    expect(states[states.length - 1].instanceId).toBe('wi_1')
  })

  it('keeps a readable note when the gateway rejects entry and retries later', async () => {
    let enters = 0
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse({ detail: 'none' }, 404, 'Not Found')
      if (pathEnding(call, '/sessions/enter')) {
        enters += 1
        if (enters === 1) return jsonResponse({ detail: 'destination at capacity' }, 503, 'Service Unavailable')
        return jsonResponse(sessionPayload())
      }
      if (pathEnding(call, '/sessions/heartbeat')) return jsonResponse(heartbeatPayload())
      return jsonResponse({ left: true, reason: 'left' })
    })
    const states: MultiplayerSessionState[] = []
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 0, z: 9, yaw: 0 }),
      onState: state => states.push(state),
      heartbeatMs: 5000,
    }))

    await controller.start()
    const failed = states[states.length - 1]
    expect(failed.phase).toBeNull()
    expect(failed.note).toContain('destination at capacity')
    expect(IDLE_MULTIPLAYER_STATE.phase).toBeNull()

    // Coming back online retries the enter without waiting for the retry timer.
    await controller.onOnline()
    expect(calls.filter(call => pathEnding(call, '/sessions/enter')).length).toBe(2)
    expect(states[states.length - 1].phase).toBe('active')
  })

  it('deduplicates concurrent establish calls during a reconnect storm', async () => {
    let releaseCurrent = () => {}
    const currentGate = new Promise<void>(resolve => { releaseCurrent = resolve })
    let currentCalls = 0
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) {
        currentCalls += 1
        return jsonResponse({ detail: 'none' }, 404, 'Not Found')
      }
      if (pathEnding(call, '/sessions/enter')) return jsonResponse(sessionPayload())
      if (pathEnding(call, '/sessions/heartbeat')) return jsonResponse(heartbeatPayload())
      return jsonResponse({ left: true, reason: 'left' })
    })
    const originalFetch = globalThis.fetch
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/sessions/current')) {
        await currentGate
        return originalFetch(input, init)
      }
      return originalFetch(input, init)
    }))
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 0, z: 9, yaw: 0 }),
      heartbeatMs: 5000,
    }))

    const first = controller.start()
    const second = controller.onOnline()
    const third = controller.onOnline()
    releaseCurrent()
    await Promise.all([first, second, third])

    expect(currentCalls).toBe(1)
    expect(calls.filter(call => pathEnding(call, '/sessions/enter')).length).toBe(1)
  })

  it('adds reconnect jitter and stops automatic retries at the attempt cap until online', async () => {
    vi.useFakeTimers()
    try {
      vi.spyOn(Math, 'random').mockReturnValue(0.5)
      let currentCalls = 0
      installFetch(call => {
        if (pathEnding(call, '/sessions/current')) {
          currentCalls += 1
          return jsonResponse({ detail: 'none' }, 404, 'Not Found')
        }
        if (pathEnding(call, '/sessions/enter')) return jsonResponse({ detail: 'down' }, 503, 'Service Unavailable')
        return jsonResponse({ left: true, reason: 'left' })
      })
      const controller = track(new MultiplayerSessionController({
        destinationId: 'orvyne-lane',
        getPosition: () => ({ x: 0, z: 9, yaw: 0 }),
        heartbeatMs: 5000,
      }))

      await controller.start()
      expect(currentCalls).toBe(1)
      // First retry waits base delay plus half of the jitter window.
      await vi.advanceTimersByTimeAsync(5500)
      expect(currentCalls).toBe(2)
      // An online event during the retry window triggers one immediate check.
      await controller.onOnline()
      expect(currentCalls).toBe(3)

      await vi.advanceTimersByTimeAsync(20 * 60_000)
      const capped = currentCalls
      await vi.advanceTimersByTimeAsync(10 * 60_000)
      expect(currentCalls).toBe(capped)
      await controller.onOnline()
      expect(currentCalls).toBeGreaterThan(capped)
    } finally {
      vi.useRealTimers()
    }
  })

  it('stops beating after stop and leaves only once', async () => {
    const calls = installFetch(call => {
      if (pathEnding(call, '/sessions/current')) return jsonResponse({ detail: 'none' }, 404, 'Not Found')
      if (pathEnding(call, '/sessions/enter')) return jsonResponse(sessionPayload())
      if (pathEnding(call, '/sessions/heartbeat')) return jsonResponse(heartbeatPayload())
      return jsonResponse({ left: true, reason: 'left' })
    })
    const controller = track(new MultiplayerSessionController({
      destinationId: 'orvyne-lane',
      getPosition: () => ({ x: 0, z: 9, yaw: 0 }),
      heartbeatMs: 15,
    }))

    await controller.start()
    controller.stop()
    controller.stop()
    const beatsAtStop = calls.filter(call => pathEnding(call, '/sessions/heartbeat')).length
    await sleep(60)

    expect(calls.filter(call => pathEnding(call, '/sessions/heartbeat')).length).toBe(beatsAtStop)
    expect(calls.filter(call => pathEnding(call, '/sessions/leave')).length).toBe(1)
    expect(await controller.onOnline()).toBeUndefined()
    expect(calls.filter(call => pathEnding(call, '/sessions/heartbeat')).length).toBe(beatsAtStop)
  })
})
