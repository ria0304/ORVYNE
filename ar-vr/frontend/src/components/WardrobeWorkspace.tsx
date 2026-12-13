import { useMemo, type CSSProperties } from 'react'
import type { WardrobeItem } from '../lib/wardrobe3d'
import { summariseWardrobe, wearCount, type WearLog } from '../lib/wearTracking'
import type { AvatarOutfitItem, AvatarOutfitSlot } from '../lib/avatarOutfit'
import { avatarOutfitPieces } from '../lib/avatarOutfit'
import { buildFitting } from '../lib/tryOnFitting'
import { AvatarPreview } from './AvatarPreview'
import type { AvatarProps } from './AvatarCustomisation'

export interface WardrobeWorkspaceProps {
  items: WardrobeItem[] | null
  loading: boolean
  error: string | null
  selectedId: string | null
  onSelect: (id: string | null) => void
  onRetry: () => void
  equippedItem?: AvatarOutfitItem | null
  onEquip?: (item: WardrobeItem) => void
  onUnequip?: (slot: AvatarOutfitSlot) => void
  /** The saved avatar and what it wears. When both are given, the selected garment is previewed on the same avatar used in the world, TryOn and VELARIS. */
  avatarProps?: AvatarProps
  avatarOutfit?: AvatarOutfitItem[]
  /** Local avatar-equip wear log (adds to any WYA-reported wear_count). */
  wearLog?: WearLog
}

const stackStyle: CSSProperties = { display: 'grid', gap: 8 }
const messageStyle: CSSProperties = { margin: 0, color: 'var(--ory-text)' }
const errorStyle: CSSProperties = {
  padding: '0.6rem',
  border: '1px solid rgba(248, 113, 113, 0.6)',
  borderRadius: 8,
  background: 'rgba(127, 29, 29, 0.2)',
  color: 'var(--ory-danger)',
}
const retryStyle: CSSProperties = {
  marginTop: 8,
  padding: '0.35rem 0.65rem',
  border: '1px solid rgba(248, 113, 113, 0.7)',
  borderRadius: 8,
  background: 'rgba(127, 29, 29, 0.35)',
  color: 'var(--ory-danger)',
  cursor: 'pointer',
}
const listStyle: CSSProperties = { display: 'grid', gap: 6, margin: 0, padding: 0, listStyle: 'none' }
const itemStyle = (selected: boolean): CSSProperties => ({
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'flex-start',
  gap: 2,
  width: '100%',
  padding: '0.55rem 0.65rem',
  textAlign: 'left',
  border: `1px solid ${selected ? 'var(--ory-gold)' : 'rgba(148, 163, 184, 0.35)'}`,
  borderRadius: 8,
  background: selected ? 'rgba(216, 185, 138, 0.18)' : 'rgba(255, 255, 255, 0.04)',
  color: 'var(--ory-text)',
  cursor: 'pointer',
})
const metaStyle: CSSProperties = { color: 'var(--ory-muted)', fontSize: '0.8rem' }
const detailStyle: CSSProperties = {
  marginTop: 4,
  padding: '0.6rem',
  border: '1px solid rgba(96, 165, 250, 0.4)',
  borderRadius: 8,
  background: 'rgba(30, 64, 175, 0.12)',
}
const actionStyle = (enabled: boolean): CSSProperties => ({
  padding: '0.35rem 0.65rem',
  border: `1px solid ${enabled ? 'rgba(96, 165, 250, 0.8)' : 'rgba(148, 163, 184, 0.35)'}`,
  borderRadius: 8,
  background: enabled ? 'rgba(59, 130, 246, 0.25)' : 'rgba(148, 163, 184, 0.12)',
  color: enabled ? 'var(--ory-wya)' : 'var(--ory-muted)',
  cursor: enabled ? 'pointer' : 'not-allowed',
})

const itemName = (item: WardrobeItem) => item.name ?? item.item_id
const sustainabilityLabel = (score?: number) => {
  if (typeof score !== 'number' || !Number.isFinite(score)) return null
  if (score >= 75) return `Sustainability ${score}/100 (low impact)`
  if (score >= 45) return `Sustainability ${score}/100 (moderate)`
  return `Sustainability ${score}/100 (high impact)`
}

const itemMeta = (item: WardrobeItem) => [
  item.category,
  item.color,
  item.fabric,
  item.brand,
  typeof item.price === 'number' ? `$${item.price}` : null,
].filter(Boolean).join(' · ')

const sustainabilityHint = (score?: number) => {
  if (typeof score !== 'number' || !Number.isFinite(score)) return null
  if (score >= 75) return 'Lower impact choice — great for repeat wear.'
  if (score >= 45) return 'Moderate impact — consider pairing with long-life staples.'
  return 'Higher impact — balance with sustainable pieces or rewear often.'
}

export function WardrobeWorkspace({ items, loading, error, selectedId, onSelect, onRetry, equippedItem, onEquip, onUnequip, avatarProps, avatarOutfit, wearLog }: WardrobeWorkspaceProps) {
  const selected = items?.find(item => item.item_id === selectedId) ?? null
  const fitting = useMemo(() => buildFitting(avatarOutfit ?? [], selected), [avatarOutfit, selected])
  const fittingPieces = useMemo(() => avatarOutfitPieces(fitting.outfit), [fitting.outfit])
  const showAvatar = !!avatarProps && !!avatarOutfit
  const selectedIsEquipped = !!selected && !!equippedItem && equippedItem.item_id === selected.item_id

  return (
    <div aria-label="WYA garment workspace" style={stackStyle}>
      {loading && (
        <p role="status" aria-label="WYA garments status" style={messageStyle}>Loading WYA garments…</p>
      )}

      {!loading && error && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{error}</p>
          <button type="button" aria-label="Retry WYA browse" style={retryStyle} onClick={onRetry}>Retry</button>
        </div>
      )}

      {!loading && !error && items?.length === 0 && (
        <p style={messageStyle}>Your home wardrobe is empty. Add garments in WYA or buy clothing in the mall, then return home to wear it.</p>
      )}

      {!loading && !error && !!items?.length && (
        <>
          <p style={{ ...messageStyle, color: 'var(--ory-muted)' }}>
            {items.length} garment{items.length === 1 ? '' : 's'} in your personal wardrobe (WYA) · select one to preview or wear
          </p>
          {(() => {
            const insights = summariseWardrobe(items, wearLog ?? {})
            return (
              <p role="status" aria-label="Wardrobe insights" style={{ ...messageStyle, color: 'var(--ory-muted)', fontSize: '0.82rem' }}>
                {insights.worn} of {insights.total} worn ({insights.totalWears} wears)
                {insights.mostWorn ? ` · most loved: ${insights.mostWorn.label} ×${insights.mostWorn.count}` : ''}
                {insights.averageSustainability !== null ? ` · avg sustainability ${insights.averageSustainability}/100` : ''}
                {insights.unworn > 0 ? ` · ${insights.unworn} still unworn` : ''}
              </p>
            )
          })()}
          {showAvatar && (
            <div role="region" aria-label="Preview on your avatar" style={stackStyle} data-testid="wya-avatar-fit" data-fit-status={fitting.status}>
              <AvatarPreview avatarProps={avatarProps!} avatarOutfit={fittingPieces} height={260} expression={fitting.status === 'worn' ? 'happy' : 'neutral'} />
              <p style={{ ...messageStyle, color: 'var(--ory-muted)', fontSize: '0.8rem' }}>
                {fitting.status === 'none' && 'This is your saved avatar. Select a garment to see it on you.'}
                {fitting.status === 'trying' && `Previewing ${fitting.candidate?.name ?? 'garment'} on your saved avatar. Not worn yet.`}
                {fitting.status === 'worn' && `${fitting.candidate?.name ?? 'This garment'} is already on your avatar.`}
              </p>
            </div>
          )}
          <div role="list" aria-label="WYA garments" style={listStyle}>
            {items.map(item => {
              const isSelected = item.item_id === selectedId
              const meta = itemMeta(item)
              return (
                <div role="listitem" key={item.item_id}>
                  <button
                    type="button"
                    aria-label={`Select ${itemName(item)}`}
                    aria-pressed={isSelected}
                    style={itemStyle(isSelected)}
                    onClick={() => onSelect(isSelected ? null : item.item_id)}
                  >
                    <strong>{itemName(item)}</strong>
                    {meta && <span style={metaStyle}>{meta}</span>}
                    {item.representation && (
                      <span style={metaStyle}>
                        3D: {item.representation.fidelity_label}
                        {item.representation.model_url ? ' · model ready' : ''}
                        {item.representation.stale ? ' · stale' : ''}
                      </span>
                    )}
                  </button>
                </div>
              )
            })}
          </div>
          {selected && (
            <div role="region" aria-label="Workspace selected garment" style={detailStyle}>
              <strong>{itemName(selected)}</strong>
              {itemMeta(selected) && <div style={metaStyle}>{itemMeta(selected)}</div>}
              {(typeof selected.wear_count === 'number' || (wearLog && wearCount(wearLog, selected.item_id) > 0)) && (
                <div style={metaStyle}>
                  Worn ×{((typeof selected.wear_count === 'number' ? selected.wear_count : 0) + (wearLog ? wearCount(wearLog, selected.item_id) : 0))}
                  {wearLog?.[selected.item_id]?.lastWornAt ? ` · last worn ${wearLog[selected.item_id].lastWornAt.slice(0, 10)}` : ''}
                </div>
              )}
              {typeof selected.sustainability_score === 'number' && Number.isFinite(selected.sustainability_score) && (
                <div style={{ ...metaStyle, marginTop: 4, color: selected.sustainability_score >= 75 ? '#86efac' : selected.sustainability_score >= 45 ? '#fcd34d' : '#fca5a5' }}>
                  Sustainability: {selected.sustainability_score}/100 · {sustainabilityHint(selected.sustainability_score)}
                </div>
              )}
              {selected.representation && (
                <div style={metaStyle}>
                  3D representation: {selected.representation.fidelity_label}
                  {selected.representation.model_url ? ' (GLB available)' : ' (procedural geometry only)'}
                   {selected.representation.physically_accurate_fit ? '' : ' · fit is approximate'}
                 </div>
               )}
               <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                 <button
                   type="button"
                   aria-label="Wear selected garment"
                   disabled={!onEquip || selectedIsEquipped}
                   style={actionStyle(!!onEquip && !selectedIsEquipped)}
                   onClick={() => { if (selected && onEquip) onEquip(selected) }}
                 >
                   {selectedIsEquipped ? 'Worn by avatar' : 'Wear garment'}
                 </button>
                 {selectedIsEquipped && equippedItem && onUnequip && (
                   <button
                     type="button"
                     aria-label="Remove worn garment"
                     style={actionStyle(true)}
                     onClick={() => onUnequip(equippedItem.slot)}
                   >
                     Remove garment
                   </button>
                 )}
               </div>
             </div>
          )}
        </>
      )}
    </div>
  )
}
