import { useEffect, useRef, useState } from 'react'
import { STARTER_LOOKS } from '../state/mission'
import type { Look } from '../state/types'
import { PresenceSection, type PresenceSectionProps } from './SocialPanel'

/**
 * Co-op Studio (R2 B3): the in-game shared-editing drawer built on the
 * existing presence services. Players in the same place see each other's
 * avatars/outfits live, emote and chat, and share venue-object state in
 * server order (world-object sync in the canvas). Outfit changes are
 * per-player — they cannot conflict — and the last change made here can
 * be undone. When the presence socket is down the drawer says so plainly
 * instead of pretending partners can see you.
 */
export function CoopStudioPanel({ presence, look, onPickLook, onWearWardrobe }: {
  presence?: PresenceSectionProps
  look: Look | null
  onPickLook: (look: Look) => void
  /** Direct wear+save path (no drawer close, no stale-draft race). */
  onWearWardrobe?: (look: Look) => void | Promise<void>
}) {
  const [undoStack, setUndoStack] = useState<Look[]>([])
  const prevLookRef = useRef<Look | null>(null)
  const applyingUndoRef = useRef(false)

  // Track look changes so the last one made anywhere (mirror, wardrobe,
  // this drawer) can be walked back. Undo applications are not re-pushed.
  useEffect(() => {
    const prev = prevLookRef.current
    prevLookRef.current = look
    if (applyingUndoRef.current) {
      applyingUndoRef.current = false
      return
    }
    if (prev && look && prev.name !== look.name) {
      setUndoStack(stack => [...stack.slice(-9), prev])
    }
  }, [look])

  const wearLook = (next: Look) => {
    if (onWearWardrobe) void onWearWardrobe(next)
    else onPickLook(next)
  }

  const undoLook = () => {
    const previous = undoStack[undoStack.length - 1]
    if (!previous) return
    applyingUndoRef.current = true
    setUndoStack(stack => stack.slice(0, -1))
    wearLook(previous)
  }

  return (
    <div className="ory-style-panel">
      <p className="ory-lead">
        Co-edit together, live in this place: outfits, emotes and chat sync to everyone here.
        Venue lights and doors you toggle arrive in server order — outfit changes are yours alone and never conflict.
      </p>
      {!presence?.connected && (
        <p className="ory-error" role="alert">
          Offline — you are not connected to the shared place right now. Partners cannot see you,
          and your changes apply locally only until you reconnect.
        </p>
      )}
      {presence && <PresenceSection {...presence} />}
      <h3 className="ory-mission-season">Shared look</h3>
      <p className="ory-note">
        {look ? `You are wearing “${look.name}” — partners see it on your avatar as soon as it saves.` : 'No look worn yet — pick one below and partners will see it.'}
      </p>
      <div className="ory-chip-row" aria-label="Starter looks to wear together">
        {STARTER_LOOKS.map(starter => (
          <button
            key={starter.id} type="button"
            className={look?.name === starter.name ? 'active' : ''}
            onClick={() => wearLook(starter)}
            aria-label={`Wear ${starter.name}`}
          >
            {starter.name}
          </button>
        ))}
      </div>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" disabled={undoStack.length === 0} onClick={undoLook}>
          Undo last look change{undoStack.length ? ` (back to ${undoStack[undoStack.length - 1].name})` : ''}
        </button>
      </div>
    </div>
  )
}
