import { useEffect } from 'react'

export interface PauseMenuProps {
  open: boolean
  isGuest: boolean
  onResume: () => void
  onOpenSettings: () => void
  onSaveAndTitle: () => void
}

/**
 * Esc pause menu: resume, settings, or save & quit to title. The world
 * itself is frozen by the shell via the `paused` prop while this is open;
 * opening settings closes the menu and opens the settings drawer instead.
 */
export default function PauseMenu({ open, isGuest, onResume, onOpenSettings, onSaveAndTitle }: PauseMenuProps) {
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.code === 'Escape') onResume()
    }
    globalThis.addEventListener('keydown', onKey)
    return () => globalThis.removeEventListener('keydown', onKey)
  }, [open, onResume])

  if (!open) return null
  return (
    <div className="ory-pause-backdrop" role="dialog" aria-modal="true" aria-label="Paused">
      <div className="ory-pause-card">
        <p className="ory-eyebrow">Paused</p>
        <h2>ORVYNE</h2>
        {isGuest && <p className="ory-note">Guest session — progress saves on this device only.</p>}
        <div className="ory-pause-actions">
          <button type="button" className="ory-btn ory-btn--primary" onClick={onResume} autoFocus>Back to the Lane</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onOpenSettings}>Settings & controls</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onSaveAndTitle}>Save & title screen</button>
        </div>
        <p className="ory-note">Esc resumes · WASD move · E interact · P photo mode</p>
      </div>
    </div>
  )
}
