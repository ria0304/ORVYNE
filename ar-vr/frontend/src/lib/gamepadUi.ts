export type GamepadUiAction = 'up' | 'down' | 'left' | 'right' | 'activate' | 'back'

export type GamepadUiBindings = Record<GamepadUiAction, number>

export type FocusDirection = 'up' | 'down' | 'left' | 'right'

export interface FocusRect {
  left: number
  top: number
  right: number
  bottom: number
}

export const DEFAULT_GAMEPAD_UI_BINDINGS: GamepadUiBindings = {
  up: 12,
  down: 13,
  left: 14,
  right: 15,
  activate: 0,
  back: 1,
}

export const GAMEPAD_UI_ACTIONS: GamepadUiAction[] = ['up', 'down', 'left', 'right', 'activate', 'back']

const STORAGE_KEY = 'orvyne.gamepad.uiBindings'
const buttonIndex = (value: unknown, fallback: number) => {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return fallback
  const parsed = Math.floor(Number(value))
  return Number.isFinite(parsed) && parsed >= 0 && parsed <= 31 ? parsed : fallback
}

export function normalizeGamepadUiBindings(value: unknown): GamepadUiBindings {
  const source = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  return GAMEPAD_UI_ACTIONS.reduce((next, action) => {
    next[action] = buttonIndex(source[action], DEFAULT_GAMEPAD_UI_BINDINGS[action])
    return next
  }, {} as GamepadUiBindings)
}

let currentBindings: GamepadUiBindings | null = null
const listeners = new Set<() => void>()

export function getGamepadUiBindings(): GamepadUiBindings {
  if (currentBindings) return { ...currentBindings }
  if (typeof localStorage === 'undefined') return { ...DEFAULT_GAMEPAD_UI_BINDINGS }
  try {
    currentBindings = normalizeGamepadUiBindings(JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null'))
  } catch {
    currentBindings = { ...DEFAULT_GAMEPAD_UI_BINDINGS }
  }
  return { ...currentBindings }
}

export function setGamepadUiBindings(value: unknown): GamepadUiBindings {
  currentBindings = normalizeGamepadUiBindings(value)
  if (typeof localStorage !== 'undefined') {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(currentBindings)) } catch {}
  }
  listeners.forEach(listener => listener())
  return { ...currentBindings }
}

export function resetGamepadUiBindings(): GamepadUiBindings {
  return setGamepadUiBindings(DEFAULT_GAMEPAD_UI_BINDINGS)
}

export function subscribeGamepadUiBindings(listener: () => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

const centre = (rect: FocusRect) => ({
  x: (rect.left + rect.right) / 2,
  y: (rect.top + rect.bottom) / 2,
})

export function focusScore(current: FocusRect, candidate: FocusRect, direction: FocusDirection): number | null {
  const from = centre(current)
  const to = centre(candidate)
  const dx = to.x - from.x
  const dy = to.y - from.y
  if (direction === 'left' && dx >= -1) return null
  if (direction === 'right' && dx <= 1) return null
  if (direction === 'up' && dy >= -1) return null
  if (direction === 'down' && dy <= 1) return null
  const primary = direction === 'left' || direction === 'right' ? Math.abs(dx) : Math.abs(dy)
  const secondary = direction === 'left' || direction === 'right' ? Math.abs(dy) : Math.abs(dx)
  return primary + secondary * 1.6
}

export function bestFocusIndex(current: FocusRect, candidates: FocusRect[], direction: FocusDirection): number {
  let best = -1
  let bestScore = Infinity
  for (let i = 0; i < candidates.length; i++) {
    const score = focusScore(current, candidates[i], direction)
    if (score !== null && score < bestScore) {
      best = i
      bestScore = score
    }
  }
  return best
}
