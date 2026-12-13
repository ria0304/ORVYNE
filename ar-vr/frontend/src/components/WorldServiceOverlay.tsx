import { LunaPage, TryOnPage, VelarisPage, WyaPage } from '../pages/SimplePages'
import type { AvatarProps } from './AvatarCustomisation'
import type { AvatarOutfitItem, AvatarOutfitSlot } from '../lib/avatarOutfit'
import { WORLD_SERVICE_LABELS, type WorldServiceId } from '../lib/worldServices'
import type { Notify } from '../hooks/useToast'

export interface WorldServiceOverlayProps {
  service: WorldServiceId | null
  onClose: () => void
  toast: Notify
  avatarProps: AvatarProps
  avatarOutfit: AvatarOutfitItem[]
  onEquipOutfit: (item: AvatarOutfitItem) => void
  onClearOutfitSlot: (slot: AvatarOutfitSlot) => void
  onRestoreOutfit: (items: AvatarOutfitItem[]) => void
}

export function WorldServiceOverlay({ service, onClose, toast, avatarProps, avatarOutfit, onEquipOutfit, onClearOutfitSlot, onRestoreOutfit }: WorldServiceOverlayProps) {
  if (!service) return null
  return (
    <div
      data-world-service-overlay="true"
      role="dialog"
      aria-modal="true"
      aria-label={WORLD_SERVICE_LABELS[service]}
      style={{ position: 'fixed', inset: 0, zIndex: 90, background: 'rgba(8, 6, 20, 0.92)', display: 'flex', flexDirection: 'column' }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '0.75rem 1rem', borderBottom: '1px solid var(--ory-line-strong)', background: 'var(--ory-glass-strong)' }}>
        <div>
          <span className="ory-eyebrow" style={{ margin: 0 }}>In-world service</span>
          <strong style={{ display: 'block' }}>{WORLD_SERVICE_LABELS[service]}</strong>
        </div>
        <button type="button" className="ory-btn" aria-label="Back to world" onClick={onClose}>← Back to world</button>
      </div>
      <div style={{ flex: 1, overflow: 'auto', padding: '1rem' }}>
        {service === 'wya' && (
          <WyaPage
            toast={toast}
            avatarProps={avatarProps}
            avatarOutfit={avatarOutfit}
            onEquipOutfit={onEquipOutfit}
            onClearOutfitSlot={onClearOutfitSlot}
          />
        )}
        {service === 'tryon' && (
          <TryOnPage
            toast={toast}
            avatarProps={avatarProps}
            avatarOutfit={avatarOutfit}
            onEquipOutfit={onEquipOutfit}
            onClearOutfitSlot={onClearOutfitSlot}
            onRestoreOutfit={onRestoreOutfit}
          />
        )}
        {service === 'velaris' && (
          <VelarisPage
            toast={toast}
            avatarProps={avatarProps}
            avatarOutfit={avatarOutfit}
            onEquipOutfit={onEquipOutfit}
            onClearOutfitSlot={onClearOutfitSlot}
          />
        )}
        {service === 'luna' && <LunaPage toast={toast} />}
      </div>
    </div>
  )
}
