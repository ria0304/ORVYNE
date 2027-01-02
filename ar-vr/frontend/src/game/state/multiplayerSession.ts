import { ApiError } from '../../lib/api'
import {
  enterMultiplayer,
  fetchMultiplayerSession,
  heartbeatMultiplayer,
  leaveMultiplayer,
  type MultiplayerPeer,
  type MultiplayerPosition,
  type MultiplayerQuality,
  type MultiplayerSession,
} from '../../lib/multiplayer'

/**
 * Client for the gateway's durable multiplayer session protocol
 * (`/api/world/multiplayer`). Presence over WebSocket carries the live
 * positions; this controller owns the HTTP side: instance membership,
 * monotonic input sequences the server acknowledges, measured quality,
 * server-side position reconciliation, and resume after a dropped socket or
 * a suspended tab. A destination change tears the old session down and joins
 * the new one; stopping leaves the instance slot cleanly.
 */

export const MULTIPLAYER_HEARTBEAT_MS = 15_000
export const MULTIPLAYER_MIN_RETRY_MS = 3_000
export const MULTIPLAYER_MAX_RETRY_MS = 60_000
export const MULTIPLAYER_RECONNECT_JITTER_MS = 1_000
export const MAX_RETRY_ATTEMPTS = 10
export const MULTIPLAYER_RETRY_MS = 5_000
const QUALITY_WINDOW = 20

export interface MultiplayerSessionState {
  phase: MultiplayerSession['phase'] | null
  destinationId: string | null
  instanceId: string | null
  population: number
  peers: MultiplayerPeer[]
  quality: MultiplayerQuality | null
  resumed: boolean
  note: string
}

export const IDLE_MULTIPLAYER_STATE: MultiplayerSessionState = {
  phase: null,
  destinationId: null,
  instanceId: null,
  population: 0,
  peers: [],
  quality: null,
  resumed: false,
  note: '',
}

export interface MultiplayerSessionOptions {
  destinationId: string
  getPosition: () => { x: number; z: number; yaw?: number }
  onState?: (state: MultiplayerSessionState) => void
  onResync?: (position: MultiplayerPosition) => void
  heartbeatMs?: number
}

function describeError(error: unknown): string {
  const message = error instanceof Error ? error.message : 'unknown error'
  return message.slice(0, 160)
}

export class MultiplayerSessionController {
  private readonly destinationId: string
  private readonly getPosition: () => { x: number; z: number; yaw?: number }
  private readonly onState?: (state: MultiplayerSessionState) => void
  private readonly onResync?: (position: MultiplayerPosition) => void
  private readonly heartbeatMs: number
  private stopped = false
  private session: MultiplayerSession | null = null
  private timer: ReturnType<typeof setTimeout> | null = null
  private inputSequence = 0
  private retryDelay = MULTIPLAYER_RETRY_MS
  private lastRttMs: number | null = null
  private lastJitterMs = 0
  private beatSamples = 0
  private beatFailures = 0
  private activeBeat: Promise<void> | null = null
  private establishInFlight: Promise<void> | null = null
  private enterInFlight: Promise<void> | null = null
  private retryAttempts = 0
  private state: MultiplayerSessionState = { ...IDLE_MULTIPLAYER_STATE }

  constructor(options: MultiplayerSessionOptions) {
    this.destinationId = options.destinationId
    this.getPosition = options.getPosition
    this.onState = options.onState
    this.onResync = options.onResync
    this.heartbeatMs = Math.max(10, options.heartbeatMs ?? MULTIPLAYER_HEARTBEAT_MS)
  }

  /** Resume our existing session for this destination, or enter a new instance. */
  start(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    return this.establish()
  }

  /** Browser came back online or the tab became visible: beat now, or re-enter. */
  onOnline(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    this.retryAttempts = 0
    if (!this.session) {
      this.clearTimer()
      return this.establish()
    }
    return this.beat()
  }

  /** Leave the instance and stop all timers. Safe to call more than once. */
  stop(): void {
    if (this.stopped) return
    this.stopped = true
    this.clearTimer()
    const session = this.session
    this.session = null
    if (session && session.phase !== 'left') {
      void leaveMultiplayer('left').catch(() => undefined)
    }
  }

  private establish(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    if (this.establishInFlight) return this.establishInFlight
    this.establishInFlight = this.runEstablish().finally(() => {
      this.establishInFlight = null
    })
    return this.establishInFlight
  }

  private async runEstablish(): Promise<void> {
    this.clearTimer()
    const existing = await fetchMultiplayerSession().catch(() => null)
    if (this.stopped) return
    if (existing && existing.phase !== 'left' && existing.destinationId === this.destinationId) {
      this.adopt(existing)
      this.retryAttempts = 0
      await this.beat()
      return
    }
    await this.enter()
  }

  private adopt(session: MultiplayerSession): void {
    this.session = session
    this.inputSequence = Math.max(this.inputSequence, session.sequence.lastInput)
    this.emit({
      phase: session.phase,
      destinationId: session.destinationId,
      instanceId: session.instance?.id ?? null,
      population: session.instance?.population ?? 0,
      peers: session.peers,
      quality: session.quality,
      resumed: session.resumedCount > 0,
      note: '',
    })
  }

  private enter(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    if (this.enterInFlight) return this.enterInFlight
    this.enterInFlight = this.runEnter().finally(() => {
      this.enterInFlight = null
    })
    return this.enterInFlight
  }

  private async runEnter(): Promise<void> {
    try {
      const session = await enterMultiplayer(this.destinationId, { position: this.positionPayload() })
      if (this.stopped) {
        if (session.phase !== 'left') void leaveMultiplayer('left').catch(() => undefined)
        return
      }
      this.adopt(session)
      this.retryDelay = MULTIPLAYER_RETRY_MS
      this.retryAttempts = 0
      this.schedule(this.heartbeatMs)
    } catch (error) {
      if (this.stopped) return
      this.emit({
        ...IDLE_MULTIPLAYER_STATE,
        destinationId: this.destinationId,
        note: `World instance unavailable — ${describeError(error)}`,
      })
      this.scheduleRetry()
    }
  }

  private beat(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    if (this.activeBeat) return this.activeBeat
    this.activeBeat = this.runBeat().finally(() => {
      this.activeBeat = null
    })
    return this.activeBeat
  }

  private async runBeat(): Promise<void> {
    const session = this.session
    if (!session) {
      await this.establish()
      return
    }
    this.clearTimer()
    this.inputSequence += 1
    const startedAt = Date.now()
    try {
      const heartbeat = await heartbeatMultiplayer({
        inputSequence: this.inputSequence,
        position: this.positionPayload(),
        ...(this.lastRttMs === null
          ? {}
          : {
              quality: {
                latencyMs: this.lastRttMs,
                packetLoss: this.beatSamples > 0 ? this.beatFailures / this.beatSamples : 0,
                jitterMs: this.lastJitterMs,
              },
            }),
      })
      if (this.stopped) return
      const rtt = Math.max(0, Date.now() - startedAt)
      this.lastJitterMs = this.lastRttMs === null ? 0 : Math.abs(rtt - this.lastRttMs)
      this.lastRttMs = rtt
      this.beatSamples += 1
      if (heartbeat.reconciliation.resync && heartbeat.reconciliation.authoritativePosition) {
        this.onResync?.(heartbeat.reconciliation.authoritativePosition)
      }
      this.retryDelay = MULTIPLAYER_RETRY_MS
      this.retryAttempts = 0
      this.emit({
        ...this.state,
        phase: 'active',
        quality: heartbeat.quality,
        note: '',
      })
      if (this.beatSamples >= QUALITY_WINDOW) {
        this.beatSamples = 0
        this.beatFailures = 0
      }
      this.schedule(this.heartbeatMs)
    } catch (error) {
      if (this.stopped) return
      if (error instanceof ApiError && (error.status === 404 || error.status === 410)) {
        // The session expired or was closed: re-enter (resumes or transitions).
        this.session = null
        await this.enter()
        return
      }
      this.beatSamples += 1
      this.beatFailures += 1
      this.emit({
        ...this.state,
        note: `World instance connection trouble — ${describeError(error)}`,
      })
      this.scheduleRetry()
    }
  }

  private positionPayload(): MultiplayerPosition {
    const position = this.getPosition()
    const x = Number.isFinite(position.x) ? position.x : 0
    const z = Number.isFinite(position.z) ? position.z : 0
    const yaw = Number.isFinite(position.yaw) ? Number(position.yaw) : 0
    return { x, y: 0, z, yaw }
  }

  private emit(next: MultiplayerSessionState): void {
    this.state = next
    this.onState?.(next)
  }

  private schedule(delay: number): void {
    this.clearTimer()
    if (this.stopped) return
    this.timer = setTimeout(() => {
      this.timer = null
      void this.beat()
    }, Math.max(10, delay))
  }

  private scheduleRetry(): void {
    if (this.stopped) return
    if (this.retryAttempts >= MAX_RETRY_ATTEMPTS) {
      this.clearTimer()
      return
    }
    const jitter = Math.floor(Math.random() * (MULTIPLAYER_RECONNECT_JITTER_MS + 1))
    this.schedule(Math.max(MULTIPLAYER_MIN_RETRY_MS, this.retryDelay) + jitter)
    this.retryAttempts += 1
    this.retryDelay = Math.min(MULTIPLAYER_MAX_RETRY_MS, this.retryDelay * 2)
  }

  private clearTimer(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer)
      this.timer = null
    }
  }
}
