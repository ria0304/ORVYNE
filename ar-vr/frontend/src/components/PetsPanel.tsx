import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import {
  PET_ACCESSORIES, PET_CARE, PET_CARE_LIST, PET_COAT_SWATCHES, PET_NEEDS, PET_SPECIES, PET_SPECIES_LIST,
  formatCooldown, moodLabel, needTone, mostUrgentNeed, remainingCooldown,
  type Pet, type PetAccessory, type PetCareAction, type PetSpecies,
} from '../lib/pets'

const buttonStyle = {
  padding: '0.3rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)',
  background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: 'pointer', fontSize: '0.72rem',
} as const

const needColor = (value: number) => value <= 25 ? 'var(--ory-danger)' : value <= 55 ? 'var(--ory-warn)' : 'var(--ory-success)'

export function PetsPanel({ pets, maxPets, busy, note, loadedAt, onAdopt, onCare, onUpdate, onClose }: {
  pets: Pet[]
  maxPets: number
  busy: boolean
  note?: string
  loadedAt: number
  onAdopt: (species: PetSpecies, name: string) => Promise<void>
  onCare: (petId: string, action: PetCareAction) => Promise<void>
  onUpdate: (petId: string, patch: { name?: string; accessory?: PetAccessory; coatColor?: string }) => Promise<void>
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const [species, setSpecies] = useState<PetSpecies>('dog')
  const [adoptName, setAdoptName] = useState('')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const secondsSinceFetch = Math.max(0, (now - loadedAt) / 1000)

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Pets" tabIndex={-1}
      style={{ position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', width: 'min(680px, 94%)', maxHeight: '88vh', overflow: 'auto', padding: '1rem', background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)', boxShadow: 'var(--ory-shadow-lg)', zIndex: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>Pets</strong>
        <button onClick={onClose} aria-label="Close pets" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <p style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', margin: '8px 0' }}>
        Your animal companions live in your home. They get hungry, sleepy and lonely over time, so check in and care for them.
      </p>
      {note && <p role="status" style={{ color: 'var(--ory-warn)', fontSize: '0.78rem', margin: '0 0 8px' }}>{note}</p>}

      {pets.length === 0 && (
        <p style={{ color: 'var(--ory-muted)', fontSize: '0.8rem', padding: '0.75rem', border: '1px dashed var(--ory-line-strong)', borderRadius: 8 }}>
          You have not adopted a pet yet. Choose a companion below.
        </p>
      )}

      <div style={{ display: 'grid', gap: 10 }}>
        {pets.map(pet => {
          const urgent = mostUrgentNeed(pet.needs)
          return (
            <section key={pet.petId} aria-label={`Pet ${pet.name}`}
              style={{ padding: '0.8rem', borderRadius: 10, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.03)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span aria-hidden="true" style={{ fontSize: '1.4rem' }}>{PET_SPECIES[pet.species].icon}</span>
                <strong style={{ fontSize: '1rem' }}>{pet.name}</strong>
                <span style={{ fontSize: '0.72rem', color: 'var(--ory-muted)' }}>{PET_SPECIES[pet.species].label} · {moodLabel(pet.mood)}</span>
                <span style={{ fontSize: '0.72rem', color: needColor(urgent.value) }}>
                  {urgent.value <= 25 ? `Needs ${PET_NEEDS.find(n => n.key === urgent.key)?.label.toLowerCase()}` : 'Doing well'}
                </span>
              </div>

              <div role="group" aria-label={`${pet.name} needs`} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: '4px 12px', margin: '8px 0' }}>
                {PET_NEEDS.map(need => (
                  <div key={need.key}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.68rem', color: 'var(--ory-muted)' }}>
                      <span>{need.icon} {need.label}</span><span>{pet.needs[need.key]}</span>
                    </div>
                    <div role="progressbar" aria-label={`${pet.name} ${need.label}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pet.needs[need.key]}
                      style={{ height: 5, borderRadius: 999, background: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
                      <div data-tone={needTone(pet.needs[need.key])} style={{ height: '100%', width: `${pet.needs[need.key]}%`, background: needColor(pet.needs[need.key]) }} />
                    </div>
                  </div>
                ))}
              </div>

              <div role="group" aria-label={`${pet.name} care`} style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {PET_CARE_LIST.map(action => {
                  const remaining = remainingCooldown(pet, action, secondsSinceFetch)
                  return (
                    <button key={action} type="button" style={{ ...buttonStyle, opacity: busy || remaining > 0 ? 0.55 : 1 }}
                      disabled={busy || remaining > 0}
                      title={PET_CARE[action].description}
                      aria-label={`${PET_CARE[action].label} ${pet.name}`}
                      onClick={() => void onCare(pet.petId, action)}>
                      {PET_CARE[action].icon} {PET_CARE[action].label}{remaining > 0 ? ` (${formatCooldown(remaining)})` : ''}
                    </button>
                  )
                })}
              </div>

              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
                <label htmlFor={`pet-name-${pet.petId}`} style={{ fontSize: '0.7rem', color: 'var(--ory-muted)' }}>Name</label>
                <input id={`pet-name-${pet.petId}`} aria-label={`Rename ${pet.name}`} maxLength={40}
                  value={drafts[pet.petId] ?? pet.name}
                  onChange={e => setDrafts(prev => ({ ...prev, [pet.petId]: e.target.value }))}
                  style={{ width: 130, padding: '0.25rem 0.45rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
                <button type="button" style={buttonStyle} disabled={busy || !(drafts[pet.petId] ?? pet.name).trim()}
                  onClick={() => void onUpdate(pet.petId, { name: (drafts[pet.petId] ?? pet.name).trim() })}>Save name</button>
                <label htmlFor={`pet-accessory-${pet.petId}`} style={{ fontSize: '0.7rem', color: 'var(--ory-muted)' }}>Accessory</label>
                <select id={`pet-accessory-${pet.petId}`} value={pet.accessory} disabled={busy}
                  onChange={e => void onUpdate(pet.petId, { accessory: e.target.value as PetAccessory })}
                  style={{ padding: '0.25rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}>
                  {PET_ACCESSORIES.map(accessory => <option key={accessory} value={accessory}>{accessory}</option>)}
                </select>
                <span aria-hidden="true" style={{ width: 1, height: 18, background: 'var(--ory-line-strong)', margin: '0 4px' }} />
                {PET_COAT_SWATCHES.map(color => (
                  <button key={color} type="button" aria-label={`${pet.name} coat ${color}`} aria-pressed={pet.coatColor === color}
                    className="ory-luna-swatch" data-active={pet.coatColor === color}
                    style={{ background: color }} disabled={busy}
                    onClick={() => void onUpdate(pet.petId, { coatColor: color })} />
                ))}
              </div>
            </section>
          )
        })}
      </div>

      {pets.length < maxPets && (
        <section aria-label="Adopt a pet" style={{ marginTop: 12, padding: '0.8rem', borderRadius: 10, border: '1px dashed var(--ory-gold)', background: 'rgba(216,185,138,0.06)' }}>
          <strong style={{ fontSize: '0.85rem' }}>Adopt a companion ({pets.length}/{maxPets})</strong>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', margin: '8px 0' }}>
            {PET_SPECIES_LIST.map(option => (
              <button key={option} type="button" style={{ ...buttonStyle, borderColor: species === option ? 'var(--ory-gold)' : 'var(--ory-line-strong)' }}
                aria-pressed={species === option} onClick={() => setSpecies(option)}>
                {PET_SPECIES[option].icon} {PET_SPECIES[option].label}
              </button>
            ))}
          </div>
          <p style={{ margin: '0 0 8px', fontSize: '0.72rem', color: 'var(--ory-muted)' }}>{PET_SPECIES[species].blurb}</p>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input aria-label="New pet name" value={adoptName} maxLength={40} placeholder="Name your pet"
              onChange={e => setAdoptName(e.target.value)}
              style={{ flex: 1, minWidth: 180, padding: '0.35rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
            <button type="button" style={{ ...buttonStyle, opacity: busy || !adoptName.trim() ? 0.5 : 1 }}
              disabled={busy || !adoptName.trim()}
              onClick={() => { void onAdopt(species, adoptName.trim()); setAdoptName('') }}>
              Adopt
            </button>
          </div>
        </section>
      )}
    </div>
  )
}
