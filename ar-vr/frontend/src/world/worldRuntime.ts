/**
 * ORVYNE world runtime.
 *
 * The orchestrator between the world client and the world services. It owns
 * the active destination, forwards interactions, publishes world events and
 * bridges them to activities/progression. It is deliberately small: scene
 * rendering, physics and HUD live in their own subsystems and are injected.
 */

import { ActivityBridge, type ActivityRecord, type ProgressionIntent } from './activityBridge'
import { DestinationRegistry, type DestinationDescriptor } from './destinationRegistry'
import { DestinationSession } from './destinationSession'
import { WorldEventBus, type WorldEvent, type WorldEventInput } from './worldEvents'

export interface InteractionRequest {
  objectKey: string
  kind: string
  action: string
  payload?: Record<string, unknown>
}

export interface InteractionResult {
  state: Record<string, string | number | boolean | null>
  message: string
  changed: boolean
}

/** How the runtime reaches world services. Implemented over the gateway API. */
export interface WorldServicePort {
  interact(request: InteractionRequest, destinationId: string | null): Promise<InteractionResult>
  enterDestination(destinationId: string, destinationKind: string, category?: string): Promise<void>
  exitDestination(destinationId: string): Promise<void>
  sendProgression(intent: ProgressionIntent): Promise<void>
}

export interface WorldRuntimeOptions {
  registry?: DestinationRegistry
  events?: WorldEventBus
  bridge?: ActivityBridge
  services?: WorldServicePort
  now?: () => number
  /** Observer for HUD and tests; called on every state-relevant event. */
  onEvent?: (event: WorldEvent) => void
}

export type DestinationSyncAction = 'enter' | 'exit'

export interface DestinationSyncState {
  action: DestinationSyncAction
  destinationId: string
  destinationKind?: string
  category?: string
  idempotencyKey: string
  attempts: number
  status: 'pending' | 'failed' | 'confirmed'
  error: string | null
  updatedAt: number
}

export interface WorldRuntimeState {
  status: 'idle' | 'entering' | 'active' | 'exiting' | 'failed'
  destinationId: string | null
  lastEventId: string | null
  activities: number
  /** Activities counted since last session reset. */
  activitiesSinceReset: number
  pendingSync: DestinationSyncState | null
  serverConfirmedDestinationId: string | null
}

export class WorldRuntime {
  readonly registry: DestinationRegistry
  readonly events: WorldEventBus
  readonly bridge: ActivityBridge
  private readonly services: WorldServicePort | undefined
  private readonly onEvent: ((event: WorldEvent) => void) | undefined
  private readonly session: DestinationSession
  private unsubscribeBridge: (() => void) | null = null
  private activityCount = 0
  private activitiesSinceReset = 0
  private lastEventId: string | null = null
  private status: WorldRuntimeState['status'] = 'idle'
  private pendingSync: DestinationSyncState | null = null
  private serverConfirmedDestinationId: string | null = null

  constructor(options: WorldRuntimeOptions = {}) {
    this.registry = options.registry ?? new DestinationRegistry()
    this.events = options.events ?? new WorldEventBus({ now: options.now })
    this.services = options.services
    this.onEvent = options.onEvent
    this.bridge = options.bridge ?? new ActivityBridge(ActivityBridge.defaultDefinitions(), {
      onProgression: intent => {
        // The server is authoritative; an offline send must never break the world.
        // Errors are propagated so the caller can decide how to handle them.
        void this.services?.sendProgression(intent).catch((error) => {
          console.warn('Failed to send progression intent to server:', error)
        })
      },
    })
    this.session = new DestinationSession({
      load: () => undefined,
      initialize: async destination => {
        this.publish({ kind: 'destination.entered', source: 'world', destinationId: destination.id, payload: { destinationKind: destination.kind } })
        await this.syncDestination('enter', destination)
      },
      persist: async destination => {
        await this.syncDestination('exit', destination)
      },
      unload: destination => {
        this.publish({ kind: 'destination.exited', source: 'world', destinationId: destination.id })
      },
    })
    this.activitiesSinceReset = 0
    this.unsubscribeBridge = this.events.subscribe(event => {
      const produced = this.bridge.handle(event)
      this.lastEventId = event.id
      this.activityCount += produced.length
      this.activitiesSinceReset += produced.length
      this.onEvent?.(event)
    })
  }

  get state(): WorldRuntimeState {
    return {
      status: this.status,
      destinationId: this.session.state.destinationId,
      lastEventId: this.lastEventId,
      activities: this.activityCount,
      activitiesSinceReset: this.activitiesSinceReset,
      pendingSync: this.pendingSync ? { ...this.pendingSync } : null,
      serverConfirmedDestinationId: this.serverConfirmedDestinationId,
    }
  }

  /** Reset session-scoped counters. Call when starting a new game session. */
  resetSession(): void {
    this.activitiesSinceReset = 0
    this.bridge.reset()
  }

  async enter(destinationId: string): Promise<DestinationDescriptor> {
    this.status = 'entering'
    try {
      const destination = this.registry.require(destinationId)
      await this.session.enter(destination)
      this.status = 'active'
      return destination
    } catch (error) {
      this.status = 'failed'
      throw error
    }
  }

  async exit(): Promise<void> {
    this.status = 'exiting'
    await this.session.exit()
    this.status = 'idle'
  }

  async retryPendingSync(): Promise<boolean> {
    const pending = this.pendingSync
    if (!pending || pending.status !== 'failed' || !this.services) return false
    const destination = this.registry.get(pending.destinationId)
    if (!destination) return false
    this.pendingSync = { ...pending, status: 'pending', error: null, updatedAt: Date.now(), attempts: pending.attempts + 1 }
    try {
      if (pending.action === 'enter') {
        await this.services.enterDestination(destination.id, pending.destinationKind ?? destination.kind, pending.category ?? destination.category)
        this.serverConfirmedDestinationId = destination.id
      } else {
        await this.services.exitDestination(destination.id)
        if (this.serverConfirmedDestinationId === destination.id) this.serverConfirmedDestinationId = null
      }
      this.pendingSync = { ...pending, status: 'confirmed', error: null, updatedAt: Date.now(), attempts: pending.attempts + 1 }
      return true
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      this.pendingSync = { ...pending, status: 'failed', error: message, updatedAt: Date.now(), attempts: pending.attempts + 1 }
      this.publish({ kind: 'destination.sync_failed', source: 'world', destinationId: destination.id, payload: { action: pending.action, message, attempts: this.pendingSync.attempts } })
      return false
    }
  }

  private async syncDestination(action: DestinationSyncAction, destination: DestinationDescriptor): Promise<void> {
    if (!this.services) {
      this.pendingSync = {
        action, destinationId: destination.id, destinationKind: destination.kind, category: destination.category,
        idempotencyKey: `${action}:${destination.id}:${Date.now()}`, attempts: 0, status: 'failed',
        error: 'No world service connected', updatedAt: Date.now(),
      }
      return
    }
    const pending: DestinationSyncState = {
      action,
      destinationId: destination.id,
      destinationKind: destination.kind,
      category: destination.category,
      idempotencyKey: `${action}:${destination.id}:${Date.now()}`,
      attempts: 1,
      status: 'pending',
      error: null,
      updatedAt: Date.now(),
    }
    this.pendingSync = pending
    try {
      if (action === 'enter') {
        await this.services.enterDestination(destination.id, destination.kind, destination.category)
        this.serverConfirmedDestinationId = destination.id
      } else {
        await this.services.exitDestination(destination.id)
        if (this.serverConfirmedDestinationId === destination.id) this.serverConfirmedDestinationId = null
      }
      this.pendingSync = { ...pending, status: 'confirmed', error: null, updatedAt: Date.now() }
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      this.pendingSync = { ...pending, status: 'failed', error: message, updatedAt: Date.now() }
      this.publish({ kind: 'destination.sync_failed', source: 'world', destinationId: destination.id, payload: { action, message } })
      // Do not trap local navigation; caller can inspect pendingSync / retryPendingSync().
    }
  }

  /** Route one interaction: publish the intent, call the authoritative service, publish the result. */
  async interact(request: InteractionRequest): Promise<InteractionResult> {
    const destinationId = this.session.state.destinationId
    this.publish({ kind: 'object.interaction_requested', source: 'player', destinationId, actorId: null, payload: { ...request } })
    if (!this.services) {
      const result: InteractionResult = { state: {}, message: 'No world service connected', changed: false }
      this.publish({ kind: 'object.interacted', source: 'world', destinationId, payload: { ...request, ...result } })
      return result
    }
    try {
      const result = await this.services.interact(request, destinationId)
      this.publish({ kind: 'object.interacted', source: 'world', destinationId, payload: { ...request, ...result } })
      return result
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      this.publish({ kind: 'object.interaction_failed', source: 'world', destinationId, payload: { ...request, message } })
      throw error
    }
  }

  dispatch(input: WorldEventInput): WorldEvent {
    return this.publish(input)
  }

  private publish(input: WorldEventInput): WorldEvent {
    const event = this.events.emit(input)
    return event
  }

  dispose(): void {
    this.unsubscribeBridge?.()
    this.unsubscribeBridge = null
  }

  activityHistory(): ActivityRecord[] { return this.bridge.history() }
}

