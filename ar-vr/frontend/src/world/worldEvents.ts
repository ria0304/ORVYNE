/**
 * ORVYNE world event envelope.
 *
 * Every world activity - entering a destination, interacting with an object,
 * opening a station, advancing a story, completing a shared activity - is
 * expressed as one typed event. Subsystems publish events; the activity bridge
 * and persistence consume them. This replaces the ad-hoc call sites that
 * previously connected venue interactions to progression.
 *
 * The bus is synchronous and ordered per source. It never throws into a
 * publisher: a failing listener is isolated and reported through `onError`.
 */

export type WorldEventSource = 'player' | 'npc' | 'world' | 'service' | 'system'

/**
 * Every kind the runtime itself publishes or the activity bridge reacts to.
 * The `(string & {})` tail keeps the bus open to subsystem-specific kinds
 * while giving known kinds autocomplete + a typed payload (below).
 */
export type KnownWorldEventKind =
  | 'destination.entered'
  | 'destination.exited'
  | 'object.interaction_requested'
  | 'object.interacted'
  | 'object.interaction_failed'
  | 'home.built'
  | 'room.discovered'
  | 'furniture.placed'
  | 'station.opened'
  | 'outfit.saved'
  | 'garment.tried'
  | 'jewellery.created'
  | 'creation.saved'
  | 'presence.player_met'
  | 'presence.activity_completed'
  | 'story.advanced'
  | 'luna.chatted'

export type WorldEventKind = KnownWorldEventKind | (string & {})

/** Payload shapes for the known kinds; unknown kinds stay `Record<string, unknown>`. */
export interface WorldEventPayloadMap {
  'destination.entered': { destinationKind?: string }
  'destination.exited': Record<string, never>
  'object.interaction_requested': { objectKey?: string; kind?: string; action?: string }
  'object.interacted': { objectKey?: string; kind?: string; action?: string; changed?: boolean }
  'object.interaction_failed': { objectKey?: string; kind?: string; action?: string; message?: string }
  'home.built': { rooms?: number }
  'room.discovered': { roomId?: string }
  'furniture.placed': { count?: number }
  'station.opened': { station?: string }
  'outfit.saved': { lookId?: string; items?: number }
  'garment.tried': { itemId?: string; name?: string }
  'jewellery.created': { jewelryType?: string }
  'creation.saved': { creationId?: string }
  'presence.player_met': { userId?: string }
  'presence.activity_completed': { activityId?: string }
  'story.advanced': { missionId?: string; giver?: string }
  'luna.chatted': Record<string, never>
  'destination.sync_failed': { destinationId?: string; action?: 'enter' | 'exit'; error?: string }
}

export type TypedWorldEvent<K extends KnownWorldEventKind> = WorldEvent<WorldEventPayloadMap[K]> & { kind: K }

export interface WorldEvent<P extends Record<string, unknown> = Record<string, unknown>> {
  /** Unique per emitted event. */
  id: string
  /** Dot-separated kind, e.g. 'destination.entered', 'object.interacted'. */
  kind: WorldEventKind
  source: WorldEventSource
  /** Destination the event happened in, when applicable. */
  destinationId: string | null
  /** The user or entity that caused it. */
  actorId: string | null
  /** Milliseconds since epoch, from the injected clock. */
  timestamp: number
  /**
   * Stable key for an event that may be replayed (reconnect, retry, duplicate
   * input). The bus delivers a given key at most once.
   */
  idempotencyKey?: string
  payload: P
}

export interface WorldEventInput<P extends Record<string, unknown> = Record<string, unknown>> {
  kind: WorldEventKind
  source?: WorldEventSource
  destinationId?: string | null
  actorId?: string | null
  idempotencyKey?: string
  payload?: P
}

export type WorldEventListener = (event: WorldEvent) => void

let counter = 0

function nextEventId(now: number): string {
  counter = (counter + 1) % Number.MAX_SAFE_INTEGER
  return `we_${now.toString(36)}_${counter.toString(36)}`
}

export class WorldEventBus {
  private readonly listeners = new Set<WorldEventListener>()
  private readonly kindListeners = new Map<string, Set<WorldEventListener>>()
  private readonly onError: (error: unknown, event: WorldEvent) => void
  private readonly now: () => number
  private lastEventId: string | null = null
  private readonly seenKeys = new Set<string>()
  private readonly maxSeenKeys = 2048

  constructor(options: { now?: () => number; onError?: (error: unknown, event: WorldEvent) => void } = {}) {
    this.now = options.now ?? (() => Date.now())
    this.onError = options.onError ?? (() => undefined)
  }

  get last(): string | null { return this.lastEventId }

  emit<P extends Record<string, unknown> = Record<string, unknown>>(input: WorldEventInput<P>): WorldEvent<P> {
    const key = input.idempotencyKey
    const duplicate = Boolean(key && this.seenKeys.has(key))
    if (key && !duplicate) {
      this.seenKeys.add(key)
      if (this.seenKeys.size > this.maxSeenKeys) {
        const oldest = this.seenKeys.values().next().value
        if (oldest !== undefined) this.seenKeys.delete(oldest)
      }
    }
    const event: WorldEvent<P> = {
      id: nextEventId(this.now()),
      kind: input.kind,
      source: input.source ?? 'world',
      destinationId: input.destinationId ?? null,
      actorId: input.actorId ?? null,
      timestamp: this.now(),
      idempotencyKey: key,
      payload: input.payload ?? ({} as P),
    }
    if (duplicate) return event
    this.lastEventId = event.id
    for (const listener of [...this.listeners]) {
      this.deliver(listener, event)
    }
    for (const listener of [...(this.kindListeners.get(event.kind) ?? [])]) {
      this.deliver(listener, event)
    }
    return event
  }

  subscribe(listener: WorldEventListener): () => void {
    this.listeners.add(listener)
    return () => { this.listeners.delete(listener) }
  }

  subscribeKind(kind: string, listener: WorldEventListener): () => void {
    const set = this.kindListeners.get(kind) ?? new Set<WorldEventListener>()
    set.add(listener)
    this.kindListeners.set(kind, set)
    return () => {
      set.delete(listener)
      if (set.size === 0) this.kindListeners.delete(kind)
    }
  }

  private deliver(listener: WorldEventListener, event: WorldEvent): void {
    try {
      listener(event)
    } catch (error) {
      this.onError(error, event)
    }
  }
}
