import { useEffect, useRef, type ReactNode } from 'react'
import { STATION_DEFINITIONS, type StationKind } from '../../lib/furniture'

export interface StationWorkspaceProps {
  station: StationKind
  onClose: () => void
  children?: ReactNode
}

export const STATION_WORKSPACE_TITLES: Record<StationKind, string> = {
  wardrobe: STATION_DEFINITIONS.wardrobe.label,
  'fitting-room': STATION_DEFINITIONS['fitting-room'].label,
  'display case': STATION_DEFINITIONS['display case'].label,
  workbench: STATION_DEFINITIONS.workbench.label,
  'decorative workshop': STATION_DEFINITIONS['decorative workshop'].label,
}

/**
 * Modal station surface (wardrobe/fitting/display/workbench) restored in
 * the redesigned shell: Escape or the Close button dismisses it, focus
 * lands on the dialog so keyboard/gamepad navigation starts inside it.
 */
export function StationWorkspace({ station, onClose, children }: StationWorkspaceProps) {
  const title = STATION_WORKSPACE_TITLES[station]
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ref.current?.focus()
    const onEscape = (event: KeyboardEvent) => {
      if (event.code !== 'Escape') return
      event.preventDefault()
      onClose()
    }
    window.addEventListener('keydown', onEscape)
    return () => window.removeEventListener('keydown', onEscape)
  }, [onClose])

  return (
    <div
      ref={ref}
      role="dialog"
      aria-modal="true"
      aria-label="Station workspace"
      tabIndex={-1}
      data-station={station}
      className="ory-station"
    >
      <div className="ory-station-head">
        <div>
          <p className="ory-eyebrow">Station workspace</p>
          <h2>{title}</h2>
        </div>
        <button
          type="button"
          aria-label="Close station workspace"
          className="ory-btn ory-btn--ghost ory-station-close"
          onClick={onClose}
        >
          Close
        </button>
      </div>
      <div className="ory-station-body">
        {children ?? <p className="ory-note">This station workspace is ready for its tools.</p>}
      </div>
    </div>
  )
}
