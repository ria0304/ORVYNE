import { useMemo, type CSSProperties } from 'react'
import { avatarOutfitPieces, suggestJewelleryForOutfit, velarisDesignToOutfitItem, type AvatarOutfitItem, type AvatarOutfitSlot } from '../lib/avatarOutfit'
import { buildItemFitting } from '../lib/tryOnFitting'
import { AvatarPreview } from './AvatarPreview'
import type { AvatarProps } from './AvatarCustomisation'

export const VELARIS_JEWELRY_TYPES = ['ring', 'necklace', 'pendant', 'earrings', 'bracelet'] as const
export const VELARIS_GEMSTONES = ['diamond', 'ruby', 'sapphire', 'emerald', 'pearl', 'moissanite'] as const
export const VELARIS_METALS = ['yellow gold', 'white gold', 'rose gold', 'platinum', 'silver'] as const
export const VELARIS_SHAPES = ['round', 'oval', 'pear', 'brilliant', 'cabochon'] as const

export interface VelarisFormValues {
  jewelry_type: string
  gemstone: string
  metal: string
  carat: string
  shape: string
  notes: string
}

export interface VelarisDesignSummary {
  id?: string
  name?: string
  description?: string
  jewelry_type?: string
  gemstone?: string
  metal?: string
  carat?: number
  shape?: string
}

export interface VelarisMeshSummary {
  description?: string
  format?: string
  watertight?: boolean
  vertex_count?: number
  face_count?: number
}

export type VelarisDesignState = 'idle' | 'loading' | 'generating' | 'ready' | 'error'
export type VelarisMeshState = 'idle' | 'generating' | 'ready' | 'error'

export interface OwnedJewelleryItem { id: string; name: string; image?: string; owned_qty?: number; subcategory?: string; color?: string; colors?: string[] }

export interface VelarisWorkspaceProps {
  form: VelarisFormValues
  onFormChange: (field: keyof VelarisFormValues, value: string) => void
  trends: string[] | null
  trendsLoading: boolean
  trendsError: string | null
  onLoadTrends: () => void
  designState: VelarisDesignState
  design: VelarisDesignSummary | null
  designError: string | null
  onGenerateDesign: () => void
  onRetryDesign: () => void
  meshState: VelarisMeshState
  mesh: VelarisMeshSummary | null
  meshError: string | null
  onGenerateMesh: () => void
  onRetryMesh: () => void
  equippedItem?: AvatarOutfitItem | null
  onEquip?: () => void
  onUnequip?: (slot: AvatarOutfitSlot) => void
  ownedJewellery?: OwnedJewelleryItem[]
  onEquipOwnedJewellery?: (item: OwnedJewelleryItem) => void
  /** The saved avatar and its outfit. When both are given, a generated design is previewed on the avatar. */
  avatarProps?: AvatarProps
  avatarOutfit?: AvatarOutfitItem[]
}

const stackStyle: CSSProperties = { display: 'grid', gap: 8 }
const gridStyle: CSSProperties = { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }
const messageStyle: CSSProperties = { margin: 0, color: 'var(--ory-text)' }
const hintStyle: CSSProperties = { margin: 0, color: 'var(--ory-muted)', fontSize: '0.8rem' }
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
const panelStyle: CSSProperties = {
  padding: '0.6rem',
  border: '1px solid rgba(168, 85, 247, 0.45)',
  borderRadius: 8,
  background: 'rgba(76, 29, 149, 0.16)',
}
const actionStyle = (enabled: boolean): CSSProperties => ({
  padding: '0.5rem 0.75rem',
  border: `1px solid ${enabled ? 'rgba(192, 132, 252, 0.8)' : 'rgba(148, 163, 184, 0.35)'}`,
  borderRadius: 8,
  background: enabled ? 'rgba(168, 85, 247, 0.25)' : 'rgba(148, 163, 184, 0.12)',
  color: enabled ? 'var(--ory-velaris)' : 'var(--ory-muted)',
  cursor: enabled ? 'pointer' : 'not-allowed',
})
const labelStyle: CSSProperties = { display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }
const inputStyle: CSSProperties = {
  width: '100%',
  padding: '0.35rem 0.5rem',
  border: '1px solid rgba(148, 163, 184, 0.45)',
  borderRadius: 6,
  background: 'var(--ory-panel)',
  color: 'var(--ory-text)',
}
const listStyle: CSSProperties = { display: 'grid', gap: 4, margin: 0, padding: 0, listStyle: 'none' }

export const isValidVelarisForm = (form: VelarisFormValues): boolean => {
  const carat = Number(form.carat)
  return (
    (VELARIS_JEWELRY_TYPES as readonly string[]).includes(form.jewelry_type) &&
    (VELARIS_GEMSTONES as readonly string[]).includes(form.gemstone) &&
    (VELARIS_METALS as readonly string[]).includes(form.metal) &&
    (VELARIS_SHAPES as readonly string[]).includes(form.shape) &&
    Number.isFinite(carat) && carat > 0 && carat <= 10
  )
}

const select = (
  label: string,
  value: string,
  options: readonly string[],
  onChange: (value: string) => void,
) => (
  <label style={labelStyle}>
    {label}
    <select aria-label={label} value={value} style={inputStyle} onChange={event => onChange(event.target.value)}>
      {options.map(option => <option key={option} value={option}>{option}</option>)}
    </select>
  </label>
)

export function VelarisWorkspace({
  form,
  onFormChange,
  trends,
  trendsLoading,
  trendsError,
  onLoadTrends,
  designState,
  design,
  designError,
  onGenerateDesign,
  onRetryDesign,
  meshState,
  mesh,
  meshError,
  onGenerateMesh,
  onRetryMesh,
  equippedItem,
  onEquip,
  onUnequip,
  ownedJewellery,
  onEquipOwnedJewellery,
  avatarProps,
  avatarOutfit,
}: VelarisWorkspaceProps) {
  const designBusy = designState === 'generating'
  const canGenerateDesign = isValidVelarisForm(form) && !designBusy && designState !== 'loading'
  const canGenerateMesh = designState === 'ready' && !!design && meshState !== 'generating'
  const hasWornJewellery = equippedItem?.source === 'velaris'
  const showFit = !!avatarProps && !!avatarOutfit
  const fitting = useMemo(
    () => buildItemFitting(avatarOutfit ?? [], designState === 'ready' && design ? velarisDesignToOutfitItem(design) : null),
    [avatarOutfit, design, designState],
  )
  const fittingPieces = useMemo(() => avatarOutfitPieces(fitting.outfit), [fitting.outfit])
  const outfitSuggestion = useMemo(() => suggestJewelleryForOutfit(avatarOutfit ?? []), [avatarOutfit])

  return (
    <div aria-label="VELARIS jewellery workspace" style={stackStyle}>
      <p style={hintStyle}>Design a piece with VELARIS, then build and display its 3D mesh in the room.</p>

      <div style={gridStyle}>
        {select('Jewellery type', form.jewelry_type, VELARIS_JEWELRY_TYPES, value => onFormChange('jewelry_type', value))}
        {select('Gemstone', form.gemstone, VELARIS_GEMSTONES, value => onFormChange('gemstone', value))}
        {select('Metal', form.metal, VELARIS_METALS, value => onFormChange('metal', value))}
        {select('Shape', form.shape, VELARIS_SHAPES, value => onFormChange('shape', value))}
        <label style={labelStyle}>
          Carat
          <input
            aria-label="Carat"
            type="number"
            min={0.1}
            max={10}
            step={0.1}
            value={form.carat}
            style={inputStyle}
            onChange={event => onFormChange('carat', event.target.value)}
          />
        </label>
        <label style={labelStyle}>
          Design notes
          <input
            aria-label="Design notes"
            value={form.notes}
            placeholder="Optional style or occasion"
            style={inputStyle}
            onChange={event => onFormChange('notes', event.target.value)}
          />
        </label>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
        <button type="button" aria-label="Load VELARIS design trends" disabled={trendsLoading} style={actionStyle(!trendsLoading)} onClick={onLoadTrends}>
          {trendsLoading ? 'Loading trends…' : 'Load trends'}
        </button>
        <button type="button" aria-label="Generate jewellery design" disabled={!canGenerateDesign} style={actionStyle(canGenerateDesign)} onClick={onGenerateDesign}>
          {designBusy ? 'Designing…' : 'Generate design'}
        </button>
        <button type="button" aria-label="Generate 3D mesh" disabled={!canGenerateMesh} style={actionStyle(canGenerateMesh)} onClick={onGenerateMesh}>
          {meshState === 'generating' ? 'Building mesh…' : 'Build 3D mesh'}
        </button>
      </div>

      {outfitSuggestion && (
        <div role="region" aria-label="Outfit jewellery suggestion" style={panelStyle}>
          <p style={{ ...hintStyle, color: 'var(--ory-velaris)', margin: 0 }}>
            For what you are wearing: <strong>{outfitSuggestion.metal}</strong> with <strong>{outfitSuggestion.gemstone}</strong>. {outfitSuggestion.reason}
          </p>
          <button
            type="button"
            aria-label="Apply outfit suggestion"
            style={actionStyle(true)}
            onClick={() => { onFormChange('metal', outfitSuggestion.metal); onFormChange('gemstone', outfitSuggestion.gemstone) }}
          >
            Apply suggestion
          </button>
        </div>
      )}

      {showFit && (
        <div role="region" aria-label="Preview on your avatar" style={stackStyle} data-testid="velaris-avatar-fit" data-fit-status={fitting.status}>
          <AvatarPreview avatarProps={avatarProps!} avatarOutfit={fittingPieces} height={260} expression={fitting.status === 'worn' ? 'happy' : 'neutral'} />
          <p style={hintStyle}>
            {fitting.status === 'none' && 'This is your saved avatar. Generate a design to see it on you.'}
            {fitting.status === 'trying' && `Previewing ${fitting.candidate?.name ?? 'this design'} on your saved avatar${fitting.displaced.length ? `, replacing ${fitting.displaced.map(d => d.name || d.slot).join(' and ')}` : ''}. Not worn yet.`}
            {fitting.status === 'worn' && `You are wearing ${fitting.candidate?.name ?? 'this design'}.`}
          </p>
          <p style={hintStyle}>Colour and placement on your avatar, not the generated mesh. Wearing it is available once the 3D mesh is built.</p>
        </div>
      )}

      {trendsLoading && <p role="status" aria-label="VELARIS trends status" style={messageStyle}>Loading VELARIS trends…</p>}
      {trendsError && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{trendsError}</p>
          <button type="button" aria-label="Retry VELARIS trends" style={retryStyle} onClick={onLoadTrends}>Retry trends</button>
        </div>
      )}
      {!trendsLoading && !trendsError && !!trends?.length && (
        <div style={panelStyle}>
          <p style={{ ...hintStyle, color: 'var(--ory-velaris)' }}>Current VELARIS trends</p>
          <ul aria-label="VELARIS design trends" style={listStyle}>
            {trends.map(trend => <li key={trend} style={messageStyle}>{trend}</li>)}
          </ul>
        </div>
      )}
      {!trendsLoading && !trendsError && trends?.length === 0 && (
        <p style={hintStyle}>VELARIS did not return any current trends.</p>
      )}

      {ownedJewellery && ownedJewellery.length > 0 && (
        <div role="region" aria-label="Owned jewellery" style={panelStyle}>
          <p style={{ ...hintStyle, color: 'var(--ory-velaris)', marginBottom: 6 }}>Owned jewellery</p>
          <div style={{ display: 'grid', gap: 8 }}>
            {ownedJewellery.map(item => (
              <div key={item.id} style={{ display: 'grid', gridTemplateColumns: '52px 1fr auto', gap: 8, alignItems: 'center' }}>
                {item.image ? <img src={item.image} alt={item.name} style={{ width: 52, height: 52, objectFit: 'cover', borderRadius: 8 }} /> : <div style={{ width: 52, height: 52, borderRadius: 8, background: '#222' }} />}
                <div>
                  <div style={{ color: 'var(--ory-text)', fontSize: '0.9rem' }}>{item.name}</div>
                  <div style={hintStyle}>{item.subcategory || 'jewellery'}{item.owned_qty ? ` · owned ${item.owned_qty}` : ''}</div>
                </div>
                {onEquipOwnedJewellery && <button type="button" style={actionStyle(true)} onClick={() => onEquipOwnedJewellery(item)}>Wear</button>}
              </div>
            ))}
          </div>
        </div>
      )}

      {(designState === 'loading' || designBusy) && (
        <p role="status" aria-label="VELARIS design status" style={messageStyle}>
          {designState === 'loading' ? 'Loading VELARIS designs…' : 'Generating VELARIS design…'}
        </p>
      )}
      {designError && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{designError}</p>
          <button type="button" aria-label="Retry VELARIS design" style={retryStyle} onClick={onRetryDesign}>Retry design</button>
        </div>
      )}
      {designState === 'ready' && design && (
        <div role="region" aria-label="VELARIS design summary" style={panelStyle}>
          <strong>{design.name ?? 'VELARIS design'}</strong>
          <p style={messageStyle}>
            {[
              design.jewelry_type ? design.jewelry_type[0].toUpperCase() + design.jewelry_type.slice(1) : null,
              design.gemstone,
              design.metal,
              design.carat ? `${design.carat}ct` : null,
              design.shape,
            ].filter(Boolean).join(' · ')}
          </p>
          {design.description && <p style={hintStyle}>{design.description}</p>}
          {design.id && <p style={hintStyle}>Design {design.id}</p>}
        </div>
      )}

      {meshState === 'generating' && (
        <p role="status" aria-label="VELARIS mesh status" style={messageStyle}>Generating VELARIS 3D mesh…</p>
      )}
      {meshError && (
        <div role="alert" style={errorStyle}>
          <p style={{ margin: 0 }}>{meshError}</p>
          {canGenerateMesh && (
            <button type="button" aria-label="Retry VELARIS mesh" style={retryStyle} onClick={onRetryMesh}>Retry mesh</button>
          )}
        </div>
      )}
      {meshState === 'ready' && mesh && (
        <div role="region" aria-label="VELARIS mesh result" style={panelStyle}>
          <strong>3D mesh ready</strong>
          {mesh.description && <p style={messageStyle}>{mesh.description}</p>}
          <p style={hintStyle}>
            {[
              mesh.format?.toUpperCase(),
              typeof mesh.vertex_count === 'number' ? `${mesh.vertex_count} vertices` : null,
              typeof mesh.face_count === 'number' ? `${mesh.face_count} faces` : null,
              typeof mesh.watertight === 'boolean' ? (mesh.watertight ? 'watertight' : 'open mesh') : null,
            ].filter(Boolean).join(' · ')}
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
            <button
              type="button"
              aria-label="Wear jewellery"
              disabled={!onEquip || !design}
              style={actionStyle(!!onEquip && !!design)}
              onClick={() => { if (onEquip) onEquip() }}
            >
              Wear jewellery
            </button>
            {hasWornJewellery && onUnequip && equippedItem && (
              <button
                type="button"
                aria-label="Remove worn jewellery"
                style={actionStyle(true)}
                onClick={() => onUnequip(equippedItem.slot)}
              >
                Remove worn jewellery
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
