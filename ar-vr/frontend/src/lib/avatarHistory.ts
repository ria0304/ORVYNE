/** Bounded undo/redo history for avatar creator edits. */
import type { AvatarModelSpec } from './avatarModel'

export const MAX_AVATAR_HISTORY = 30

export interface AvatarHistory {
  past: AvatarModelSpec[]
  future: AvatarModelSpec[]
}

export function emptyAvatarHistory(): AvatarHistory {
  return { past: [], future: [] }
}

/** Record the spec that was just replaced and drop any redo branch. */
export function recordAvatarHistory(history: AvatarHistory, previous: AvatarModelSpec): AvatarHistory {
  return {
    past: [...history.past, previous].slice(-MAX_AVATAR_HISTORY),
    future: [],
  }
}

export function undoAvatarHistory(
  history: AvatarHistory,
  current: AvatarModelSpec,
): { history: AvatarHistory; spec: AvatarModelSpec } {
  if (!history.past.length) return { history, spec: current }
  const spec = history.past[history.past.length - 1]
  return {
    history: {
      past: history.past.slice(0, -1),
      future: [current, ...history.future].slice(0, MAX_AVATAR_HISTORY),
    },
    spec,
  }
}

export function redoAvatarHistory(
  history: AvatarHistory,
  current: AvatarModelSpec,
): { history: AvatarHistory; spec: AvatarModelSpec } {
  if (!history.future.length) return { history, spec: current }
  const [spec, ...rest] = history.future
  return {
    history: {
      past: [...history.past, current].slice(-MAX_AVATAR_HISTORY),
      future: rest,
    },
    spec,
  }
}
