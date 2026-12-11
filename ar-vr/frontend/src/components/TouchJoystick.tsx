import { useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'

export interface JoystickVector {
  forward?: boolean
  backward?: boolean
  left?: boolean
  right?: boolean
}

/**
 * On-screen movement pad for touch devices. It reports held directions only;
 * the world's input hook merges them with keyboard and gamepad state.
 */
export function TouchJoystick({ onChange, label = 'Touch movement pad' }: { onChange: (value: JoystickVector) => void; label?: string }) {
  const padRef = useRef<HTMLDivElement | null>(null)
  const [knob, setKnob] = useState({ x: 0, y: 0 })
  const activeRef = useRef<number | null>(null)

  const update = (event: ReactPointerEvent) => {
    const pad = padRef.current
    if (!pad) return
    const rect = pad.getBoundingClientRect()
    const radius = rect.width / 2
    let dx = event.clientX - (rect.left + radius)
    let dy = event.clientY - (rect.top + radius)
    const length = Math.hypot(dx, dy)
    if (length > radius) {
      dx = (dx / length) * radius
      dy = (dy / length) * radius
    }
    setKnob({ x: dx, y: dy })
    const nx = dx / radius
    const ny = dy / radius
    onChange({
      forward: ny < -0.28,
      backward: ny > 0.28,
      left: nx < -0.28,
      right: nx > 0.28,
    })
  }

  const end = () => {
    activeRef.current = null
    setKnob({ x: 0, y: 0 })
    onChange({})
  }

  return (
    <div
      ref={padRef}
      className="ory-touch-joystick"
      role="group"
      aria-label={label}
      onPointerDown={event => {
        event.preventDefault()
        activeRef.current = event.pointerId
        event.currentTarget.setPointerCapture(event.pointerId)
        update(event)
      }}
      onPointerMove={event => {
        if (activeRef.current !== event.pointerId) return
        update(event)
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onPointerLeave={event => {
        if (activeRef.current === event.pointerId) end()
      }}
    >
      <span className="ory-touch-joystick-knob" style={{ transform: `translate(${knob.x}px, ${knob.y}px)` }} aria-hidden />
      <span className="ory-touch-joystick-hint" aria-hidden>move</span>
    </div>
  )
}
