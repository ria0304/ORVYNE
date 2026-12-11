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

export interface WorldEvent<P extends Record<string, unknown> = Record<string, unknown>> {
  /** Unique per emitted event. */
  id: string
  /** Dot-separated kind, e.g. 'destination.entered', 'object.interacted'. */
  kind: string
  source: WorldEventSource
  /** Destination the event happened in, when applicable. */
  destinationId: string | null
  /** The user or entity that caused it. */
  actorId: string | null
  /** Milliseconds since epoch, from the injected clock. */
  timestamp: number
  payload: P
}

export interface WorldEventInput<P extends Record<string, unknown> = Record<string, unknown>> {
  kind: string
  source?: WorldEventSource
  destinationId?: string | null
  actorId?: string | null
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

  constructor(options: { now?: () => number; onError?: (error: unknown, event: WorldEvent) => void } = {}) {
    this.now = options.now ?? (() => Date.now())
    this.onError = options.onError ?? (() => undefined)
  }

  get last(): string | null { return this.lastEventId }

  emit<P extends Record<string, unknown> = Record<string, unknown>>(input: WorldEventInput<P>): WorldEvent<P> {
    const event: WorldEvent<P> = {
      id: nextEventId(this.now()),
      kind: input.kind,
      source: input.source ?? 'world',
      destinationId: input.destinationId ?? null,
      actorId: input.actorId ?? null,
      timestamp: this.now(),
      payload: input.payload ?? ({} as P),
    }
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
