import React from "react"
import { ChangeEvent, Dispatch, SetStateAction } from 'react'
import { api } from '../lib/api'
import { generateAvatar } from '../lib/avatarModel'
import { Card } from './ui'
import type { AvatarModelSpec } from '../lib/avatarModel'

export type AvatarType = 'human' | 'elf' | 'cat' | 'dog'
export interface AvatarColors { primary: number; secondary: number }
export interface AvatarProps {
  type: AvatarType
  primary: number
  secondary: number
  fullBodyImage?: string
  modelSpec?: AvatarModelSpec | null
}

const hex = (n: number) => '#' + n.toString(16).padStart(6, '0')
const ICONS: Record<AvatarType, string> = { human: '👤', elf: '🧝', cat: '🐱', dog: '🐶' }

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read image'))
    reader.readAsDataURL(file)
  })
}

export function AvatarCustomisation({ avatarType, setAvatarType, avatarColors, setAvatarColors, setAvatarProps, fullBodyImage, onAvatarSpecChange }: {
  avatarType: AvatarType
  setAvatarType: Dispatch<SetStateAction<AvatarType>>
  avatarColors: AvatarColors
  setAvatarColors: Dispatch<SetStateAction<AvatarColors>>
  setAvatarProps: Dispatch<SetStateAction<AvatarProps>>
  fullBodyImage?: string
  onAvatarSpecChange?: (spec: AvatarModelSpec | null) => void
}) {
  const [modelSpec, setModelSpec] = React.useState<AvatarModelSpec | null>(null)
  const onType = (e: ChangeEvent<HTMLSelectElement>) => {
    const type = e.target.value as AvatarType
    setAvatarType(type)
    setAvatarProps(prev => ({ ...prev, type }))
  }

  const onColor = (e: ChangeEvent<HTMLInputElement>) => {
    const key = e.target.name as keyof AvatarColors
    const color = parseInt(e.target.value.replace('#', ''), 16)
    if (Number.isNaN(color)) return
    setAvatarColors(prev => ({ ...prev, [key]: color }))
    setAvatarProps(prev => ({ ...prev, [key]: color }))
  }

  const onPhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    try {
      const dataUrl = await readFileAsDataUrl(file)
      setAvatarProps(prev => ({ ...prev, fullBodyImage: dataUrl }))
      // Generate avatar spec from the photo
      const result = await generateAvatar(dataUrl)
      setModelSpec(result.model_spec)
      if (onAvatarSpecChange) {
        onAvatarSpecChange(result.model_spec)
      }
    } catch {
      // ignore read errors
    }
  }

  const label = { display: 'block', marginBottom: '0.5rem', color: 'var(--ory-text)' } as const
  const colorInput = { width: '100%', height: '3rem', padding: 0, border: 'none', cursor: 'pointer', marginBottom: '1rem' } as const

  return (
    <Card title="Avatar Customisation" color="var(--ory-velaris)" description="Customize your avatar appearance">
      <label style={label} htmlFor="avatar-type">Avatar Type</label>
      <select
        id="avatar-type"
        value={avatarType}
        onChange={onType}
        style={{ width: '100%', padding: '0.5rem', background: 'var(--ory-panel)', border: '1px solid var(--ory-line-strong)', borderRadius: 6, color: 'var(--ory-text)', marginBottom: '1rem' }}
      >
        <option value="human">Human</option>
        <option value="elf">Elf</option>
        <option value="cat">Cat Person</option>
        <option value="dog">Dog Person</option>
      </select>

      <label style={label} htmlFor="avatar-primary">Primary Color</label>
      <input id="avatar-primary" type="color" name="primary" value={hex(avatarColors.primary)} onChange={onColor} style={colorInput} />
      <label style={label} htmlFor="avatar-secondary">Secondary Color</label>
      <input id="avatar-secondary" type="color" name="secondary" value={hex(avatarColors.secondary)} onChange={onColor} style={colorInput} />

      <label style={label} htmlFor="avatar-full-body">Full body photo</label>
      <input id="avatar-full-body" type="file" accept="image/*" onChange={onPhoto} style={{ width: '100%', marginBottom: '0.75rem', color: 'var(--ory-muted)' }} />

      {fullBodyImage ? (
        <img src={fullBodyImage} alt="Full body avatar reference" style={{ width: '100%', maxHeight: 220, objectFit: 'contain', borderRadius: 8, border: '1px solid var(--ory-line-strong)', marginBottom: '0.75rem' }} />
      ) : (
        <div
          style={{
            width: 64, height: 64, margin: '1rem auto', borderRadius: 50, display: 'flex',
            alignItems: 'center', justifyContent: 'center', fontSize: '1.6rem',
            background: hex(avatarColors.primary), border: `3px solid ${hex(avatarColors.secondary)}`,
          }}
        >
          {ICONS[avatarType]}
        </div>
      )}
      {modelSpec && onAvatarSpecChange && (
        <small style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>
          Avatar generated from photo (method: {modelSpec.method})
        </small>
      )}
    </Card>
  )
}
