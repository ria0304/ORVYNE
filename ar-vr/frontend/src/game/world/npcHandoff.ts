/**
 * NPC street↔venue handoff state (Phase 2).
 *
 * Tracks which Lane neighbours are currently inside which venue so a
 * shopkeeper isn't simultaneously on the street and behind the counter.
 * Pure state — no imports from laneNpcs or venueLife (avoids cycles).
 * Callers pass the data they need.
 */

/** npcId → destinationId of the venue they currently occupy. */
const INSIDE = new Map<string, string>()

/** Is `npcId` currently inside any venue? */
export function npcIsInside(npcId: string): boolean {
  return INSIDE.has(npcId)
}

/** Which venue `npcId` occupies, or null. */
export function npcVenue(npcId: string): string | null {
  return INSIDE.get(npcId) ?? null
}

/** Record that `npcId` has entered `destinationId`. Returns false if already inside. */
export function enterVenue(npcId: string, destinationId: string): boolean {
  if (INSIDE.has(npcId)) return false
  INSIDE.set(npcId, destinationId)
  return true
}

/** Record that `npcId` has left a venue. Returns the destination they left, or null. */
export function exitVenue(npcId: string): string | null {
  const dest = INSIDE.get(npcId)
  INSIDE.delete(npcId)
  return dest ?? null
}

/** All npcIds currently inside `destinationId`. */
export function npcsInside(destinationId: string): string[] {
  const out: string[] = []
  for (const [npcId, dest] of INSIDE) {
    if (dest === destinationId) out.push(npcId)
  }
  return out
}

/** Snapshot of inside state for persistence across stream-out/in. */
export function snapshotInside(): [string, string][] {
  return [...INSIDE.entries()]
}

/** Restore inside state from a snapshot. */
export function restoreInside(pairs: [string, string][]): void {
  INSIDE.clear()
  for (const [npcId, dest] of pairs) INSIDE.set(npcId, dest)
}
