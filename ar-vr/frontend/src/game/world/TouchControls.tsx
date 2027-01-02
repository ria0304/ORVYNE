import type { InputState } from '../../lib/player'

/**
 * Touch movement pad (extracted from WorldCanvas in R2 A3): held-button
 * movement merged with keyboard/gamepad in the input controller, plus the
 * touch interact button.
 */
export function TouchControls({ onTouch, onInteractTap }: {
  onTouch: (field: keyof InputState, down: boolean) => void
  onInteractTap: () => void
}) {
  const hold = (field: keyof InputState) => ({
    onPointerDown: () => onTouch(field, true),
    onPointerUp: () => onTouch(field, false),
    onPointerLeave: () => onTouch(field, false),
  })
  return (
    <div className="ory-touch-move" aria-label="Touch movement">
      <button type="button" {...hold('forward')} aria-label="Move forward">▲</button>
      <div>
        <button type="button" {...hold('left')} aria-label="Move left">◀</button>
        <button type="button" onClick={onInteractTap} aria-label="Interact">E</button>
        <button type="button" {...hold('right')} aria-label="Move right">▶</button>
      </div>
      <button type="button" {...hold('backward')} aria-label="Move backward">▼</button>
    </div>
  )
}
