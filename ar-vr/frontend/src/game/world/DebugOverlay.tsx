import type { RefObject } from 'react'

/**
 * F9 debug overlay (extracted from WorldCanvas in R2 A3): live renderer
 * stats readout, lane-clock scrubber and teleport shortcuts. The stats
 * span is driven imperatively by the render loop via `statsRef`.
 */
export function DebugOverlay({ statsRef, onSeek, onTeleport }: {
  statsRef: RefObject<HTMLSpanElement | null>
  onSeek: (seconds: number) => void
  onTeleport: (x: number, z: number, yaw: number) => void
}) {
  return (
    <div className="ory-debug-overlay" role="status">
      <span ref={statsRef}>measuring…</span>
      <label>
        Lane time scrub
        <input
          type="range" min={0} max={480} step={5} defaultValue={0} aria-label="Debug time scrubber"
          onChange={event => onSeek(Number(event.target.value))}
        />
      </label>
      <span className="ory-row">
        <button type="button" onClick={() => onTeleport(0, 9, 0)}>Home</button>
        <button type="button" onClick={() => onTeleport(0, -20, 0)}>Studio</button>
        <button type="button" onClick={() => onTeleport(5.4, -12, 0)}>Café</button>
      </span>
    </div>
  )
}
