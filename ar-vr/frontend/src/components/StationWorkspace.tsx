import { useEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { STATION_DEFINITIONS, type StationKind } from '../lib/furniture'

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

const shellStyle: CSSProperties = {
  position: 'absolute',
  top: '50%',
  left: '50%',
  transform: 'translate(-50%, -50%)',
  zIndex: 30,
  width: 'min(420px, calc(100% - 32px))',
  maxHeight: 'min(70vh, 520px)',
  overflow: 'auto',
  padding: '1rem',
  background: 'rgba(15, 23, 42, 0.88)',
  border: '1px solid rgba(139, 92, 246, 0.65)',
  borderRadius: 12,
  boxShadow: '0 18px 60px rgba(0, 0, 0, 0.55)',
  color: '#e5e7eb',
  fontFamily: 'system-ui, sans-serif',
}

const headerStyle: CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: '1rem',
  marginBottom: '0.75rem',
}

const titleStyle: CSSProperties = {
  margin: 0,
  fontSize: '1.05rem',
  color: '#c4b5fd',
}

const closeStyle: CSSProperties = {
  padding: '0.35rem 0.65rem',
  background: 'rgba(255, 255, 255, 0.06)',
  border: '1px solid rgba(196, 181, 253, 0.55)',
  borderRadius: 8,
  color: '#e5e7eb',
  cursor: 'pointer',
}

const bodyStyle: CSSProperties = {
  fontSize: '0.9rem',
  lineHeight: 1.5,
  opacity: 0.85,
}

export function StationWorkspace({ station, onClose, children }: StationWorkspaceProps) {
  const title = STATION_WORKSPACE_TITLES[station]
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)

  useEffect(() => {
    const onEscape = (event: KeyboardEvent) => {
      if (event.code !== 'Escape') return
      event.preventDefault()
      onClose()
    }
    window.addEventListener('keydown', onEscape)
    return () => window.removeEventListener('keydown', onEscape)
  }, [onClose])

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Station workspace" tabIndex={-1} data-station={station} style={shellStyle}>
      <div style={headerStyle}>
        <h2 style={titleStyle}>{title}</h2>
        <button type="button" aria-label="Close station workspace" style={closeStyle} onClick={onClose}>
          Close
        </button>
      </div>
      <div style={bodyStyle}>
        {children ?? <p style={{ margin: 0 }}>This station workspace is ready for its tools.</p>}
      </div>
    </div>
  )
}
