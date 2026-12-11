/**
 * ORVYNE destination session lifecycle.
 *
 * One place at a time, through an explicit lifecycle:
 *
 *   idle -> loading -> initializing -> active -> persisting -> unloading -> idle
 *                     \-> failed -> unloading
 *
 * The session owns no rendering and no HTTP: it calls injected ports so it is
 * deterministic in tests and reusable by any host (the main world, a venue
 * explorer, a future world client). Entering a second destination exits the
 * first cleanly; exiting when idle is a no-op; a failed load always disposes.
 */

import type { DestinationDescriptor } from './destinationRegistry'

export type DestinationPhase =
  | 'idle' | 'loading' | 'initializing' | 'active' | 'persisting' | 'unloading' | 'failed'

export interface SessionSnapshot {
  phase: DestinationPhase
  destinationId: string | null
  error: string | null
}

/** Host-provided ports. Each may be sync or async. */
export interface DestinationSessionPorts {
  /** Build/load scene resources for the destination (geometry, textures). */
  load(destination: DestinationDescriptor): void | Promise<void>
  /** Place the player, register colliders/entities, restore persisted state. */
  initialize(destination: DestinationDescriptor): void | Promise<void>
  /** The destination is visible and interactive. */
  enter?(destination: DestinationDescriptor): void | Promise<void>
  /** Flush significant changes (player position, object state). */
  persist(destination: DestinationDescriptor): void | Promise<void>
  /** Dispose geometry, textures and subscriptions. Must always be safe to call. */
  unload(destination: DestinationDescriptor): void | Promise<void>
  /** Optional transition observer (loading screens, analytics). */
  onPhase?(snapshot: SessionSnapshot): void
}

export class DestinationSessionError extends Error {
  constructor(message: string, readonly destinationId: string) {
    super(message)
    this.name = 'DestinationSessionError'
  }
}

function describe(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

export class DestinationSession {
  private snapshot: SessionSnapshot = { phase: 'idle', destinationId: null, error: null }
  /** The descriptor of the destination currently loaded (if any). */
  private current: DestinationDescriptor | null = null
  /** Serialises transitions so two rapid enter() calls cannot interleave. */
  private queue: Promise<void> = Promise.resolve()

  constructor(private readonly ports: DestinationSessionPorts) {}

  get state(): SessionSnapshot { return { ...this.snapshot } }

  private set(phase: DestinationPhase, destinationId: string | null, error: string | null = null): void {
    this.snapshot = { phase, destinationId, error }
    try { this.ports.onPhase?.(this.state) } catch { /* observers must never break the session */ }
  }

  private enqueue(work: () => Promise<void>): Promise<void> {
    const next = this.queue.then(work, work)
    this.queue = next.catch(() => undefined)
    return next
  }

  enter(destination: DestinationDescriptor): Promise<void> {
    return this.enqueue(async () => {
      const current = this.snapshot
      if (current.phase === 'active' && current.destinationId === destination.id) return
      if (current.phase !== 'idle') await this.exitNow()
      this.current = destination
      this.set('loading', destination.id)
      try {
        await this.ports.load(destination)
        this.set('initializing', destination.id)
        await this.ports.initialize(destination)
        await this.ports.enter?.(destination)
        this.set('active', destination.id)
      } catch (error) {
        this.set('failed', destination.id, describe(error))
        try {
          await this.ports.unload(destination)
        } catch {
          // Disposal is best-effort; the failure is already reported.
        }
        this.current = null
        this.set('idle', null, describe(error))
        throw new DestinationSessionError(`Could not enter ${destination.id}: ${describe(error)}`, destination.id)
      }
    })
  }

  exit(): Promise<void> {
    return this.enqueue(() => this.exitNow())
  }

  private async exitNow(): Promise<void> {
    const destination = this.current
    if (!destination || this.snapshot.phase === 'idle') return
    if (this.snapshot.phase === 'active') {
      this.set('persisting', destination.id)
      try {
        await this.ports.persist(destination)
      } catch {
        // A failed save must not trap the user in the destination.
      }
    }
    this.set('unloading', destination.id)
    try {
      await this.ports.unload(destination)
    } finally {
      this.current = null
      this.set('idle', null)
    }
  }
}
