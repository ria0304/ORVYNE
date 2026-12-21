import { api, ApiError } from './api'

/**
 * Typed client for the gateway's multiplayer world-session endpoints
 * (`/api/world/multiplayer`). The server is authoritative: every shape is
 * normalised and bounded here so a malformed or hostile payload cannot put
 * impossible values into the runtime, and a missing session is reported as
 * `null` so the caller can decide to re-enter rather than crash.
 */

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const finite = (value: unknown): number | null => {
  if (typeof value === 'boolean') return null
  const number = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(number) ? number : null
}

const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value))
const int = (value: unknown, fallback = 0): number => {
  const number = finite(value)
  return number === null ? fallback : Math.trunc(number)
}
const text = (value: unknown, limit: number): string =>
  typeof value === 'string' ? value.trim().slice(0, limit) : ''

export const MULTIPLAYER_QUALITY_GRADES = ['excellent', 'good', 'fair', 'poor', 'unknown'] as const
export type MultiplayerQualityGrade = typeof MULTIPLAYER_QUALITY_GRADES[number]

export interface MultiplayerQuality {
  grade: MultiplayerQualityGrade
  score: number | null
  updateHz: number
  interpolationDelayMs: number
  degraded: boolean
  reliableEvents: boolean
  measured: boolean
  latencyMs: number | null
  packetLoss: number | null
  jitterMs: number | null
}

export function normalizeMultiplayerQuality(raw: unknown): MultiplayerQuality {
  const record = isRecord(raw) ? raw : {}
  const grade = (MULTIPLAYER_QUALITY_GRADES as readonly string[]).includes(String(record.grade))
    ? (record.grade as MultiplayerQualityGrade)
    : 'unknown'
  const score = finite(record.score)
  return {
    grade,
    score: score === null ? null : clamp(Math.round(score), 0, 100),
    updateHz: clamp(int(record.update_hz, 20), 1, 30),
    interpolationDelayMs: clamp(int(record.interpolation_delay_ms, 100), 0, 1000),
    degraded: record.degraded === true,
    reliableEvents: record.reliable_events !== false,
    measured: record.measured === true,
    latencyMs: finite(record.latency_ms),
    packetLoss: finite(record.packet_loss),
    jitterMs: finite(record.jitter_ms),
  }
}

/** How often the client should send movement updates for this connection. */
export function adaptiveSendIntervalMs(quality: MultiplayerQuality): number {
  const hz = clamp(quality.updateHz || 20, 1, 30)
  return Math.round(1000 / hz)
}

export interface MultiplayerPosition {
  x: number
  y: number
  z: number
  yaw?: number
  room?: string
}

export function normalizeMultiplayerPosition(raw: unknown): MultiplayerPosition | null {
  if (!isRecord(raw)) return null
  const x = finite(raw.x)
  const y = finite(raw.y)
  const z = finite(raw.z)
  if (x === null || y === null || z === null) return null
  const yaw = finite(raw.yaw)
  const room = text(raw.room, 64)
  return {
    x,
    y,
    z,
    ...(yaw === null ? {} : { yaw }),
    ...(room ? { room } : {}),
  }
}

export interface MultiplayerPeer {
  userId: string
  role: string
  status: 'active' | 'stale'
  position: MultiplayerPosition | null
  qualityGrade: MultiplayerQualityGrade
  sequence: number
  stateVersion: number
  joinedAt: string | null
}

function normalizePeer(raw: unknown): MultiplayerPeer | null {
  if (!isRecord(raw)) return null
  const userId = text(raw.user_id, 64)
  if (!userId) return null
  const grade = (MULTIPLAYER_QUALITY_GRADES as readonly string[]).includes(String(raw.quality_grade))
    ? (raw.quality_grade as MultiplayerQualityGrade)
    : 'unknown'
  return {
    userId,
    role: text(raw.role, 16) || 'visitor',
    status: raw.status === 'stale' ? 'stale' : 'active',
    position: normalizeMultiplayerPosition(raw.position),
    qualityGrade: grade,
    sequence: Math.max(0, int(raw.sequence)),
    stateVersion: Math.max(0, int(raw.state_version)),
    joinedAt: typeof raw.joined_at === 'string' ? raw.joined_at : null,
  }
}

export interface MultiplayerInstanceSummary {
  id: string
  kind: string
  status: string
  capacity: number
  population: number
  stateVersion: number
}

function normalizeInstance(raw: unknown): MultiplayerInstanceSummary | null {
  if (!isRecord(raw)) return null
  const id = text(raw.id, 64)
  if (!id) return null
  return {
    id,
    kind: text(raw.kind, 24) || 'public',
    status: text(raw.status, 16) || 'active',
    capacity: Math.max(0, int(raw.capacity)),
    population: Math.max(0, int(raw.population)),
    stateVersion: Math.max(0, int(raw.state_version)),
  }
}

export interface MultiplayerSession {
  sessionId: string
  userId: string
  epoch: number
  phase: 'active' | 'reconnecting' | 'left'
  destinationId: string
  instance: MultiplayerInstanceSummary | null
  position: MultiplayerPosition | null
  sequence: { lastInput: number; acked: number; state: number }
  stateVersion: number
  quality: MultiplayerQuality
  resumedCount: number
  expiresEpoch: number
  serverTime: number
  peers: MultiplayerPeer[]
}

const PHASES = ['active', 'reconnecting', 'left'] as const

export function normalizeMultiplayerSession(raw: unknown): MultiplayerSession | null {
  if (!isRecord(raw)) return null
  const sessionId = text(raw.session_id, 64)
  const userId = text(raw.user_id, 64)
  if (!sessionId || !userId) return null
  const phase = (PHASES as readonly string[]).includes(String(raw.phase))
    ? (raw.phase as MultiplayerSession['phase'])
    : 'left'
  const sequence = isRecord(raw.sequence) ? raw.sequence : {}
  const peers = Array.isArray(raw.peers)
    ? raw.peers.map(normalizePeer).filter((peer): peer is MultiplayerPeer => peer !== null).slice(0, 200)
    : []
  return {
    sessionId,
    userId,
    epoch: Math.max(0, int(raw.epoch)),
    phase,
    destinationId: text(raw.destination_id, 80),
    instance: normalizeInstance(raw.instance),
    position: normalizeMultiplayerPosition(raw.position),
    sequence: {
      lastInput: Math.max(0, int(sequence.last_input)),
      acked: Math.max(0, int(sequence.acked)),
      state: Math.max(0, int(sequence.state)),
    },
    stateVersion: Math.max(0, int(raw.state_version)),
    quality: normalizeMultiplayerQuality(raw.quality),
    resumedCount: Math.max(0, int(raw.resumed_count)),
    expiresEpoch: Math.max(0, finite(raw.expires_epoch) ?? 0),
    serverTime: Math.max(0, finite(raw.server_time) ?? 0),
    peers,
  }
}

export interface MultiplayerReconciliation {
  authoritativePosition: MultiplayerPosition | null
  ackedSequence: number
  stateSequence: number
  stateVersion: number
  correction: boolean
  resync: boolean
}

export interface MultiplayerHeartbeat {
  accepted: boolean
  duplicate: boolean
  epoch: number
  ackedSequence: number
  stateVersion: number
  quality: MultiplayerQuality
  reconciliation: MultiplayerReconciliation
  serverTime: number
  expiresEpoch: number
}

export function normalizeMultiplayerHeartbeat(raw: unknown): MultiplayerHeartbeat {
  const record = isRecord(raw) ? raw : {}
  const reconciliation = isRecord(record.reconciliation) ? record.reconciliation : {}
  return {
    accepted: record.accepted === true,
    duplicate: record.duplicate === true,
    epoch: Math.max(0, int(record.epoch)),
    ackedSequence: Math.max(0, int(record.acked_sequence)),
    stateVersion: Math.max(0, int(record.state_version)),
    quality: normalizeMultiplayerQuality(record.quality),
    reconciliation: {
      authoritativePosition: normalizeMultiplayerPosition(reconciliation.authoritative_position),
      ackedSequence: Math.max(0, int(reconciliation.acked_sequence)),
      stateSequence: Math.max(0, int(reconciliation.state_sequence)),
      stateVersion: Math.max(0, int(reconciliation.state_version)),
      correction: reconciliation.correction === true,
      resync: reconciliation.resync === true,
    },
    serverTime: Math.max(0, finite(record.server_time) ?? 0),
    expiresEpoch: Math.max(0, finite(record.expires_epoch) ?? 0),
  }
}

export interface MultiplayerStateResult {
  accepted: boolean
  reason: string | null
  sequence: number | null
  stateVersion: number | null
  instanceStateVersion: number | null
  resync: boolean
}

export function normalizeMultiplayerStateResult(raw: unknown): MultiplayerStateResult {
  const record = isRecord(raw) ? raw : {}
  const sequence = finite(record.sequence ?? record.server_sequence)
  const stateVersion = finite(record.state_version ?? record.server_state_version)
  return {
    accepted: record.accepted === true,
    reason: typeof record.reason === 'string' ? record.reason : null,
    sequence: sequence === null ? null : Math.max(0, Math.trunc(sequence)),
    stateVersion: stateVersion === null ? null : Math.max(0, Math.trunc(stateVersion)),
    instanceStateVersion: finite(record.instance_state_version) === null
      ? null
      : Math.max(0, Math.trunc(finite(record.instance_state_version) as number)),
    resync: record.resync === true,
  }
}

export interface MultiplayerInstanceReport {
  destinationId: string
  instances: Array<MultiplayerInstanceSummary & {
    ownerId: string | null
    available: number
    gatewayId: string | null
    createdAt: string | null
  }>
  totalCapacity: number
  totalPopulation: number
}

export function normalizeInstanceReport(raw: unknown): MultiplayerInstanceReport {
  const record = isRecord(raw) ? raw : {}
  const instances = Array.isArray(record.instances)
    ? record.instances.flatMap((entry): MultiplayerInstanceReport['instances'] => {
        const base = normalizeInstance(entry)
        if (!base || !isRecord(entry)) return []
        return [{
          ...base,
          ownerId: typeof entry.owner_id === 'string' ? entry.owner_id : null,
          available: Math.max(0, int(entry.available)),
          gatewayId: typeof entry.gateway_id === 'string' ? entry.gateway_id : null,
          createdAt: typeof entry.created_at === 'string' ? entry.created_at : null,
        }]
      })
    : []
  return {
    destinationId: text(record.destination_id, 80),
    instances,
    totalCapacity: Math.max(0, int(record.total_capacity)),
    totalPopulation: Math.max(0, int(record.total_population)),
  }
}

// ── Calls ───────────────────────────────────────────────────────────────────

export type MultiplayerInstanceKind = 'public' | 'private' | 'friends' | 'group' | 'player'

export interface EnterMultiplayerOptions {
  kind?: MultiplayerInstanceKind
  capacity?: number
  position?: Partial<MultiplayerPosition>
  idempotencyKey?: string
}

export async function enterMultiplayer(
  destinationId: string,
  options: EnterMultiplayerOptions = {},
): Promise<MultiplayerSession> {
  const response = await api<unknown>('/api/world/multiplayer/sessions/enter', {
    method: 'POST',
    body: JSON.stringify({
      destination_id: destinationId,
      kind: options.kind ?? 'public',
      ...(options.capacity === undefined ? {} : { capacity: options.capacity }),
      ...(options.position === undefined ? {} : { position: options.position }),
      ...(options.idempotencyKey === undefined ? {} : { idempotency_key: options.idempotencyKey }),
    }),
  })
  const session = normalizeMultiplayerSession(response)
  if (!session) throw new Error('The multiplayer session response was invalid.')
  return session
}

export interface HeartbeatOptions {
  inputSequence?: number
  position?: Partial<MultiplayerPosition>
  quality?: { latencyMs: number; packetLoss: number; jitterMs: number }
}

export async function heartbeatMultiplayer(options: HeartbeatOptions = {}): Promise<MultiplayerHeartbeat> {
  const response = await api<unknown>('/api/world/multiplayer/sessions/heartbeat', {
    method: 'POST',
    body: JSON.stringify({
      ...(options.inputSequence === undefined ? {} : { input_sequence: options.inputSequence }),
      ...(options.position === undefined ? {} : { position: options.position }),
      ...(options.quality === undefined
        ? {}
        : {
            quality: {
              latency_ms: options.quality.latencyMs,
              packet_loss: options.quality.packetLoss,
              jitter_ms: options.quality.jitterMs,
            },
          }),
    }),
  })
  return normalizeMultiplayerHeartbeat(response)
}

export interface ApplyStateOptions {
  sequence?: number
  stateVersion?: number
}

export async function applyMultiplayerState(
  state: Record<string, unknown>,
  options: ApplyStateOptions = {},
): Promise<MultiplayerStateResult> {
  const response = await api<unknown>('/api/world/multiplayer/sessions/state', {
    method: 'POST',
    body: JSON.stringify({
      state,
      ...(options.sequence === undefined ? {} : { sequence: options.sequence }),
      ...(options.stateVersion === undefined ? {} : { state_version: options.stateVersion }),
    }),
  })
  return normalizeMultiplayerStateResult(response)
}

export async function leaveMultiplayer(
  reason = 'left',
  idempotencyKey?: string,
): Promise<{ left: boolean; reason: string | null }> {
  const response = await api<unknown>('/api/world/multiplayer/sessions/leave', {
    method: 'POST',
    body: JSON.stringify({
      reason,
      ...(idempotencyKey === undefined ? {} : { idempotency_key: idempotencyKey }),
    }),
  })
  const record = isRecord(response) ? response : {}
  return {
    left: record.left === true,
    reason: typeof record.reason === 'string' ? record.reason : null,
  }
}

/** Current session after a reconnect; `null` means there is nothing to resume. */
export async function fetchMultiplayerSession(): Promise<MultiplayerSession | null> {
  try {
    const response = await api<unknown>('/api/world/multiplayer/sessions/current')
    return normalizeMultiplayerSession(response)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export async function fetchDestinationInstances(destinationId: string): Promise<MultiplayerInstanceReport> {
  return normalizeInstanceReport(
    await api<unknown>(`/api/world/multiplayer/instances/${encodeURIComponent(destinationId)}`),
  )
}

export interface MultiplayerVisiblePlayer {
  userId: string
  instanceId: string
  role: string
  position: MultiplayerPosition | null
  qualityGrade: MultiplayerQualityGrade
  sequence: number
  joinedAt: string | null
}

export async function fetchDestinationPlayers(destinationId: string): Promise<MultiplayerVisiblePlayer[]> {
  const response = await api<unknown>(
    `/api/world/multiplayer/destinations/${encodeURIComponent(destinationId)}/players`,
  )
  const record = isRecord(response) ? response : {}
  if (!Array.isArray(record.players)) return []
  return record.players.flatMap((entry): MultiplayerVisiblePlayer[] => {
    if (!isRecord(entry)) return []
    const userId = text(entry.user_id, 64)
    if (!userId) return []
    const grade = (MULTIPLAYER_QUALITY_GRADES as readonly string[]).includes(String(entry.quality_grade))
      ? (entry.quality_grade as MultiplayerQualityGrade)
      : 'unknown'
    return [{
      userId,
      instanceId: text(entry.instance_id, 64),
      role: text(entry.role, 16) || 'visitor',
      position: normalizeMultiplayerPosition(entry.position),
      qualityGrade: grade,
      sequence: Math.max(0, int(entry.sequence)),
      joinedAt: typeof entry.joined_at === 'string' ? entry.joined_at : null,
    }]
  })
}
