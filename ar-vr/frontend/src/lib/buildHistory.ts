/**
 * Bounded undo/redo stacks for the home-build draft (Priority 2).
 *
 * Pure: the caller owns the present draft and passes it in on every step,
 * so the panel can keep the stacks in a ref without re-render side effects.
 */
export interface BuildHistory<T> {
  past: T[]
  future: T[]
}

export const BUILD_HISTORY_LIMIT = 50

export function emptyHistory<T>(): BuildHistory<T> {
  return { past: [], future: [] }
}

/** Record `previous` as the next undo step (dropping the oldest beyond the limit) and clear redo. */
export function recordStep<T>(history: BuildHistory<T>, previous: T, limit = BUILD_HISTORY_LIMIT): BuildHistory<T> {
  const past = [...history.past, previous]
  if (past.length > limit) past.splice(0, past.length - limit)
  return { past, future: [] }
}

/** Step back one entry, or null when there is nothing to undo. */
export function undoStep<T>(history: BuildHistory<T>, present: T): { history: BuildHistory<T>; present: T } | null {
  if (!history.past.length) return null
  return {
    history: { past: history.past.slice(0, -1), future: [...history.future, present] },
    present: history.past[history.past.length - 1],
  }
}

/** Step forward one entry, or null when there is nothing to redo. */
export function redoStep<T>(history: BuildHistory<T>, present: T): { history: BuildHistory<T>; present: T } | null {
  if (!history.future.length) return null
  return {
    history: { past: [...history.past, present], future: history.future.slice(0, -1) },
    present: history.future[history.future.length - 1],
  }
}
