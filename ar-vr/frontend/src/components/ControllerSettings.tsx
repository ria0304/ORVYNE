import { useEffect, useState } from 'react'
import { readGamepad } from '../lib/input'
import {
  GAMEPAD_UI_ACTIONS,
  getGamepadUiBindings,
  resetGamepadUiBindings,
  setGamepadUiBindings,
  type GamepadUiAction,
  type GamepadUiBindings,
} from '../lib/gamepadUi'

const LABELS: Record<GamepadUiAction, string> = {
  up: 'Navigate up',
  down: 'Navigate down',
  left: 'Navigate left',
  right: 'Navigate right',
  activate: 'Activate focused control',
  back: 'Leave focused control',
}

export function ControllerSettings({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [bindings, setBindings] = useState<GamepadUiBindings>(getGamepadUiBindings)
  const [capturing, setCapturing] = useState<GamepadUiAction | null>(null)

  useEffect(() => {
    if (!open) return
    setBindings(getGamepadUiBindings())
  }, [open])

  useEffect(() => {
    if (!open) return
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [open, onClose])

  useEffect(() => {
    if (!open || !capturing) return
    let frame = 0
    const poll = () => {
      frame = requestAnimationFrame(poll)
      const pads = typeof navigator !== 'undefined' && navigator.getGamepads ? Array.from(navigator.getGamepads()) : []
      const state = readGamepad(pads)
      if (!state.connected) return
      const index = state.buttons.findIndex(Boolean)
      if (index < 0) return
      const next = { ...bindings, [capturing]: index }
      setBindings(setGamepadUiBindings(next))
      setCapturing(null)
    }
    frame = requestAnimationFrame(poll)
    return () => cancelAnimationFrame(frame)
  }, [open, capturing, bindings])

  if (!open) return null
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Controller settings"
      style={{ position: 'fixed', inset: 0, zIndex: 80, display: 'grid', placeItems: 'center', background: 'rgba(8, 6, 20, 0.72)', padding: '1rem' }}
    >
      <div className="ory-card" style={{ width: 'min(520px, 100%)', display: 'grid', gap: '0.75rem' }}>
        <p className="ory-eyebrow" style={{ margin: 0 }}>Controller mapping</p>
        <p style={{ margin: 0, opacity: 0.78 }}>
          Move focus with the D-pad or left stick, activate with A and leave with B. Choose a row, then press the button you want to assign.
        </p>
        {GAMEPAD_UI_ACTIONS.map(action => (
          <div key={action} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem' }}>
            <span>{LABELS[action]}</span>
            <button
              type="button"
              className="ory-btn ory-btn--ghost"
              aria-label={`Remap ${LABELS[action]}`}
              onClick={() => setCapturing(action)}
            >
              {capturing === action ? 'Press a button…' : `Button ${bindings[action]}`}
            </button>
          </div>
        ))}
        <div className="ory-studio-actions">
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setBindings(resetGamepadUiBindings())}>Reset defaults</button>
          <button type="button" className="ory-btn" onClick={onClose}>Done</button>
        </div>
      </div>
    </div>
  )
}
