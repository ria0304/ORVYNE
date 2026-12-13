import { useEffect, useRef, useState, type ChangeEvent, type Dispatch, type SetStateAction } from 'react'
import { api } from '../lib/api'
import { defaultAvatarSpec, generateAvatar, normalizeAvatarModel, saveAvatarModel, saveGlbAvatar, withManualAvatarSpec, type AvatarModelSpec, type ManualAvatarPatch } from '../lib/avatarModel'
import { isSafeGlbUrl } from '../lib/avatarRig'
import type { AvatarColors, AvatarProps, AvatarType } from '../components/AvatarCustomisation'
import type { AvatarOutfitPiece } from '../lib/avatar'
import { AvatarPreview } from '../components/AvatarPreview'
import { Card, buttonStyle } from '../components/ui'
import type { Notify } from '../hooks/useToast'

const MAX_BYTES = 5 * 1024 * 1024
const ACCEPTED = ['image/png', 'image/jpeg', 'image/webp']

const hexToNumber = (value: string | undefined, fallback: number) => {
  const parsed = Number.parseInt(String(value ?? '').replace('#', ''), 16)
  return Number.isFinite(parsed) ? parsed : fallback
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read image'))
    reader.readAsDataURL(file)
  })
}

export function AvatarStudio({
  toast,
  avatarType,
  setAvatarType,
  avatarColors,
  setAvatarColors,
  avatarProps,
  setAvatarProps,
  avatarOutfit,
}: {
  toast: Notify
  avatarType: AvatarType
  setAvatarType: Dispatch<SetStateAction<AvatarType>>
  avatarColors: AvatarColors
  setAvatarColors: Dispatch<SetStateAction<AvatarColors>>
  avatarProps: AvatarProps
  setAvatarProps: Dispatch<SetStateAction<AvatarProps>>
  avatarOutfit: AvatarOutfitPiece[]
}) {
  const [photo, setPhoto] = useState<string | null>(avatarProps.fullBodyImage ?? null)
  const [spec, setSpec] = useState<AvatarModelSpec | null>(avatarProps.modelSpec ?? null)
  const [status, setStatus] = useState<'idle' | 'reading' | 'generating' | 'ready' | 'error'>(avatarProps.modelSpec ? 'ready' : 'idle')
  const [error, setError] = useState<string | null>(null)
  const [glbInput, setGlbInput] = useState(avatarProps.modelSpec?.glb_url ?? '')
  const saveTimerRef = useRef<number | null>(null)
  const saveSeqRef = useRef(0)

  useEffect(() => () => {
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current)
  }, [])

  useEffect(() => {
    api<{ model_spec?: unknown }>('/api/avatar/model')
      .then(result => {
        if (saveSeqRef.current > 0) return
        const stored = normalizeAvatarModel(result?.model_spec)
        if (stored) {
          setSpec(stored)
          setStatus('ready')
          setGlbInput(stored.glb_url ?? '')
          setAvatarProps(prev => ({ ...prev, modelSpec: stored }))
        }
      })
      .catch(() => undefined)
  }, [setAvatarProps])

  const onPhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setError(null)
    if (!ACCEPTED.includes(file.type)) {
      setError('Choose a PNG, JPEG or WEBP photograph.')
      return
    }
    if (file.size > MAX_BYTES) {
      setError('The photograph must be 5 MB or smaller.')
      return
    }
    setStatus('reading')
    try {
      const dataUrl = await readFileAsDataUrl(file)
      setPhoto(dataUrl)
      setStatus('idle')
    } catch {
      setStatus('error')
      setError('Could not read the selected photograph.')
    }
  }

  const generate = async () => {
    setError(null)
    setStatus('generating')
    try {
      const result = await generateAvatar(photo ?? undefined)
      if (!result.model_spec) throw new Error('the generator returned no model')
      setSpec(result.model_spec)
      const colorSpec = result.model_spec
      const nextColors: AvatarColors = {
        primary: hexToNumber(colorSpec.palette.top, avatarColors.primary),
        secondary: hexToNumber(colorSpec.palette.accent, avatarColors.secondary),
      }
      setAvatarColors(nextColors)
      setAvatarType('human')
      setAvatarProps(prev => ({
        ...prev,
        type: 'human',
        ...nextColors,
        fullBodyImage: photo ?? prev.fullBodyImage,
        modelSpec: colorSpec,
      }))
      setStatus('ready')
      toast('Your 3D avatar was generated from your photograph')
    } catch (e) {
      setStatus('error')
      setError(e instanceof Error ? e.message : 'Avatar generation failed')
    }
  }

  const saveReference = async () => {
    if (!photo) return
    try {
      const result = await api<{ model_spec?: unknown }>('/api/identity/avatar', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: avatarProps.modelSpec ? 'ORVYNE resident' : '',
          avatar_type: avatarType,
          primary_color: `#${avatarColors.primary.toString(16).padStart(6, '0')}`,
          secondary_color: `#${avatarColors.secondary.toString(16).padStart(6, '0')}`,
          full_body_image: photo,
        }),
      })
      const stored = normalizeAvatarModel(result?.model_spec)
      if (stored) {
        setSpec(stored)
        setStatus('ready')
        setAvatarProps(prev => ({ ...prev, modelSpec: stored }))
      }
      toast('Photograph stored privately for your avatar')
    } catch (e) {
      toast(`Could not store photograph: ${e instanceof Error ? e.message : e}`)
    }
  }

  const applyGlb = async (url: string | null) => {
    if (url !== null && !isSafeGlbUrl(url.trim())) { setError('Use an https:// link, a local path, or a base64 GLB. The skeleton is checked before it is drawn.'); return }
    try {
      setError(null)
      const next = await saveGlbAvatar(url === null ? null : url.trim())
      if (next) {
        setSpec(next)
        setAvatarProps(prev => ({ ...prev, modelSpec: next }))
      }
      if (url === null) setGlbInput('')
      toast(url === null ? 'Back to the built-in body' : 'GLB body saved. It is used only if its skeleton verifies.')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the GLB avatar')
    }
  }

  // Hand-edited identity (skin/hair/height/build) goes through the same
  // normaliser as a generated spec, then becomes the saved body everywhere.
  const applyManual = (patch: ManualAvatarPatch) => {
    const next = withManualAvatarSpec(spec, patch)
    setSpec(next)
    setStatus('ready')
    setError(null)
    setAvatarProps(prev => ({ ...prev, modelSpec: next }))
    const seq = ++saveSeqRef.current
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current)
    saveTimerRef.current = window.setTimeout(() => {
      void saveAvatarModel(next)
        .then(saved => {
          if (seq !== saveSeqRef.current || !saved) return
          setSpec(saved)
          setAvatarProps(prev => ({ ...prev, modelSpec: saved }))
        })
        .catch((e: unknown) => {
          if (seq !== saveSeqRef.current) return
          const message = e instanceof Error ? e.message : 'Avatar edits could not be saved'
          setError(`Your edits are shown here but were not saved: ${message}`)
          toast('Avatar edits could not be saved')
        })
    }, 400)
  }
  const manualBase = spec ?? defaultAvatarSpec()

  const swatches = spec ? [
    ['Skin', spec.palette.skin], ['Hair', spec.palette.hair], ['Top', spec.palette.top],
    ['Bottom', spec.palette.bottom], ['Accent', spec.palette.accent],
  ] : []

  return (
    <div className="ory-split">
      <Card title="Avatar Studio" color="var(--ory-velaris)" description="Upload a photograph, generate a genuine 3D humanoid, then confirm it for the whole world.">
        <label htmlFor="avatar-studio-photo" style={{ display: 'block', marginBottom: '0.4rem' }}>Full-body photograph</label>
        <input
          id="avatar-studio-photo"
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={onPhoto}
          style={{ width: '100%', color: 'var(--ory-muted)', marginBottom: '0.75rem' }}
        />
        {photo && <img src={photo} alt="Uploaded avatar reference" style={{ width: '100%', maxHeight: 220, objectFit: 'contain', borderRadius: 10, border: '1px solid var(--ory-line-strong)' }} />}
        {error && <p role="alert" style={{ color: 'var(--ory-danger)' }}>{error}</p>}
        <div style={{ display: 'flex', gap: 8, marginTop: '0.85rem', flexWrap: 'wrap' }}>
          <button style={buttonStyle('var(--ory-velaris)')} onClick={() => void generate()} disabled={status === 'generating' || !photo}>
            {status === 'generating' ? 'Generating 3D mesh…' : spec ? 'Regenerate avatar' : 'Generate 3D avatar'}
          </button>
          <button style={buttonStyle('var(--ory-line-strong)')} onClick={() => void saveReference()} disabled={!photo}>Store photo privately</button>
        </div>
        <label htmlFor="avatar-studio-glb" style={{ display: 'block', margin: '1rem 0 0.4rem' }}>Or use a GLB body (rigged, https link)</label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            id="avatar-studio-glb"
            type="url"
            value={glbInput}
            placeholder="https://…/avatar.glb"
            onChange={e => setGlbInput(e.target.value)}
            style={{ flex: 1, minWidth: 180, padding: '0.5rem', background: 'var(--ory-panel)', border: '1px solid var(--ory-line-strong)', borderRadius: 6, color: 'var(--ory-text)' }}
          />
          <button style={buttonStyle('var(--ory-velaris)')} onClick={() => void applyGlb(glbInput)} disabled={!glbInput.trim()}>Use GLB</button>
          {spec?.glb_url && <button style={buttonStyle('var(--ory-line-strong)')} onClick={() => void applyGlb(null)}>Remove GLB</button>}
        </div>
        <fieldset style={{ border: '1px solid var(--ory-line-strong)', borderRadius: 8, marginTop: '1rem', padding: '0.75rem' }}>
          <legend style={{ color: 'var(--ory-text)', fontSize: '0.85rem' }}>Refine by hand</legend>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'end' }}>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Skin tone
              <input aria-label="Skin tone" type="color" value={manualBase.palette.skin} onChange={e => applyManual({ skin: e.target.value })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Hair colour
              <input aria-label="Hair colour" type="color" value={manualBase.hair.color} onChange={e => applyManual({ hairColor: e.target.value })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Hair style
              <select aria-label="Hair style" value={manualBase.hair.style} onChange={e => applyManual({ hairStyle: e.target.value as AvatarModelSpec['hair']['style'] })} style={{ background: 'var(--ory-panel)', color: 'var(--ory-text)', border: '1px solid var(--ory-line-strong)', borderRadius: 6, padding: '0.35rem' }}>
                <option value="short">Short</option>
                <option value="medium">Medium</option>
                <option value="long">Long</option>
              </select>
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Height ({manualBase.body.height_m.toFixed(2)} m)
              <input aria-label="Height" type="range" min="1.4" max="2.1" step="0.01" value={manualBase.body.height_m} onChange={e => applyManual({ height_m: Number(e.target.value) })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Build ({manualBase.body.build.toFixed(2)})
              <input aria-label="Build" type="range" min="0.8" max="1.25" step="0.01" value={manualBase.body.build} onChange={e => applyManual({ build: Number(e.target.value) })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Shoulders ({manualBase.body.shoulder_width.toFixed(2)})
              <input aria-label="Shoulder width" type="range" min="0.8" max="1.25" step="0.01" value={manualBase.body.shoulder_width} onChange={e => applyManual({ shoulderWidth: Number(e.target.value) })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Head ({manualBase.body.head_scale.toFixed(2)})
              <input aria-label="Head scale" type="range" min="0.85" max="1.2" step="0.01" value={manualBase.body.head_scale} onChange={e => applyManual({ headScale: Number(e.target.value) })} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: '0.8rem', color: 'var(--ory-velaris)' }}>
              Legs ({manualBase.body.leg_length.toFixed(2)})
              <input aria-label="Leg length" type="range" min="0.85" max="1.2" step="0.01" value={manualBase.body.leg_length} onChange={e => applyManual({ legLength: Number(e.target.value) })} />
            </label>
          </div>
          <p style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', margin: '0.5rem 0 0' }}>
            Edits apply to the same body in your home, the street, WYA, TryOn and jewellery.
          </p>
        </fieldset>
        {status === 'generating' && (
          <p role="status" style={{ color: 'var(--ory-velaris)' }}>
            Analysing silhouette, skin, hair and clothing colours, then building a rigged humanoid mesh…
          </p>
        )}
        {spec && (
          <div style={{ marginTop: '1rem' }}>
            <p style={{ margin: '0 0 0.4rem', color: 'var(--ory-text)' }}>
              Method: <strong>{spec.method}</strong> · format <strong>{spec.model_format}</strong>
              {spec.fingerprint ? ` · ${spec.fingerprint}` : ''}
            </p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {swatches.map(([label, value]) => (
                <span key={label} title={value} style={{ width: 54, textAlign: 'center', fontSize: '0.7rem', color: 'var(--ory-muted)' }}>
                  <span style={{ display: 'block', height: 28, borderRadius: 6, background: value, border: '1px solid var(--ory-dim)' }} />
                  {label}
                </span>
              ))}
            </div>
            {spec.limitations.length > 0 && (
              <details style={{ marginTop: '0.75rem', color: 'var(--ory-muted)', fontSize: '0.82rem' }}>
                <summary style={{ cursor: 'pointer' }}>Honest limitations</summary>
                <ul style={{ margin: '0.4rem 0 0', paddingLeft: '1.1rem' }}>
                  {spec.limitations.map(item => <li key={item}>{item}</li>)}
                </ul>
              </details>
            )}
          </div>
        )}
      </Card>
      <Card title="Your 3D avatar" color="var(--ory-success)" description="This is the same mesh used in your home, the street, WYA, TryOn and the jewellery boutique.">
        <AvatarPreview avatarProps={avatarProps} avatarOutfit={avatarOutfit} height={360} />
        <p style={{ color: 'var(--ory-dim)', fontSize: '0.8rem', marginBottom: 0 }}>
          {spec
            ? 'Photo-derived parametric mesh. Unseen sides are plausible geometry, not a biometric reconstruction.'
            : 'Generate from a photograph to replace the default stylised humanoid.'}
        </p>
      </Card>
    </div>
  )
}
