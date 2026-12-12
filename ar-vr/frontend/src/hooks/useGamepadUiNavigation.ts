import { useEffect, useRef } from 'react'
import { readGamepad } from '../lib/input'
import {
  bestFocusIndex,
  getGamepadUiBindings,
  subscribeGamepadUiBindings,
  type FocusRect,
  type GamepadUiBindings,
} from '../lib/gamepadUi'

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type="hidden"]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

function focusableElements(): HTMLElement[] {
  if (typeof document === 'undefined') return []
  return Array.from(document.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(element => {
    if (element.getAttribute('aria-hidden') === 'true') return false
    return element.getClientRects().length > 0
  })
}

const rectOf = (element: Element): FocusRect => {
  const rect = element.getBoundingClientRect()
  return { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom }
}

export function useGamepadUiNavigation(enabled: boolean): void {
  const bindings = useRef<GamepadUiBindings>(getGamepadUiBindings())

  useEffect(() => subscribeGamepadUiBindings(() => {
    bindings.current = getGamepadUiBindings()
  }), [])

  useEffect(() => {
    if (!enabled || typeof window === 'undefined') return
    let frame = 0
    let previous: boolean[] = []

    const move = (direction: 'up' | 'down' | 'left' | 'right') => {
      const list = focusableElements()
      if (!list.length) return
      const active = document.activeElement as HTMLElement | null
      if (!active || !list.includes(active)) {
        list[0].focus()
        return
      }
      const index = bestFocusIndex(rectOf(active), list.map(rectOf), direction)
      if (index >= 0) list[index].focus()
    }

    const poll = () => {
      frame = requestAnimationFrame(poll)
      const pads = typeof navigator !== 'undefined' && navigator.getGamepads ? Array.from(navigator.getGamepads()) : []
      const state = readGamepad(pads)
      if (!state.connected) {
        previous = []
        return
      }
      const pressed = (index: number) => Boolean(state.buttons[index]) && !previous[index]
      const map = bindings.current
      if (pressed(map.up)) move('up')
      else if (pressed(map.down)) move('down')
      else if (pressed(map.left)) move('left')
      else if (pressed(map.right)) move('right')
      else if (pressed(map.activate)) {
        const active = document.activeElement as HTMLElement | null
        if (active && active !== document.body) active.click()
      } else if (pressed(map.back)) {
        const active = document.activeElement as HTMLElement | null
        if (active && active !== document.body) active.blur()
      }
      previous = state.buttons.slice()
    }

    frame = requestAnimationFrame(poll)
    return () => cancelAnimationFrame(frame)
  }, [enabled])
}
