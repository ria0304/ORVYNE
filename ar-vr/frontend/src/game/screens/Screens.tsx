import { useEffect, useState } from 'react'
import { BODY_PRESETS, presetMatches, presetPatch } from '../avatar/bodyPresets'
import type { AvatarType } from '../avatar/types'
import type { EffectiveTier, QualityTier } from '../world/quality'
import {
  listLunaVoices, lunaVoiceSupported, sanitiseLunaVoice, type LunaVoiceSettings,
} from '../luna/lunaVoice'
import { sanitiseAudioSettings, type AudioSettings } from '../../lib/audioEngine'
import { bindLabel, sanitiseGameSettings, type GameSettings } from '../settings'
import { isTimedMission, STARTER_LOOKS } from '../state/mission'
import type { Look, Mission } from '../state/types'
import {
  DEFAULT_AVATAR_FACE, withManualAvatarSpec,
  type AvatarModelSpec, type ManualAvatarPatch,
} from '../../lib/avatarModel'
import { PhotoAvatarFlow } from './PhotoAvatarFlow'
import {
  emptyAvatarHistory, recordAvatarHistory, redoAvatarHistory, undoAvatarHistory,
  type AvatarHistory,
} from '../../lib/avatarHistory'
import {
  bodySpecPatchFromMeasurements, TAPE_ZONES, tapeMeasurementPatch,
  type TapeZone,
} from '../../lib/bodyMeasurements'

export type AccountSession = {
  session_id: string
  status: string
  created_at: string | null
  expires_at: string | null
  last_activity_at: string | null
  device_info?: { user_agent?: string; ip?: string } | null
  current?: boolean
}

function describeDevice(agent: string | undefined): string {
  if (!agent) return 'Unknown device'
  const browser = /Edg\//.test(agent) ? 'Edge' : /Chrome\//.test(agent) ? 'Chrome' : /Firefox\//.test(agent) ? 'Firefox' : /Safari\//.test(agent) ? 'Safari' : 'Browser'
  const os = /Android/.test(agent) ? 'Android' : /iPhone|iPad/.test(agent) ? 'iOS' : /Windows/.test(agent) ? 'Windows' : /Mac OS X|Macintosh/.test(agent) ? 'macOS' : /Linux/.test(agent) ? 'Linux' : 'unknown system'
  return `${browser} on ${os}`
}

function formatSessionTime(value: string | null | undefined): string {
  if (!value) return 'unknown time'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'unknown time'
  return date.toLocaleString()
}

export function TitleScreen({
  savedName, canContinue, onNew, onContinue, onSettings, resumeHint,
}: {
  savedName: string
  /** Signed-in session exists even without a saved avatar yet: Continue
   *  leads into avatar creation (see OrvyneGame onContinue). */
  canContinue?: boolean
  onNew: () => void
  onContinue: () => void
  onSettings: () => void
  resumeHint?: string
}) {
  return (
    <section className="ory-title">
      <div className="ory-title-glow" aria-hidden />
      <p className="ory-eyebrow">A persistent fashion life</p>
      <h1>ORVYNE</h1>
      <p className="ory-title-copy">
        One avatar. One home. One Lane. Style the day, meet the neighbours,
        and let every choice stay in the world.
      </p>
      <div className="ory-title-actions">
        <button type="button" className="ory-btn ory-btn--primary" onClick={onNew}>New Game</button>
        <button type="button" className="ory-btn" onClick={onContinue} disabled={!savedName && !canContinue}>
          Continue{savedName ? ` · ${savedName}` : ''}
        </button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onSettings}>Settings</button>
      </div>
      {resumeHint && <p className="ory-title-resume" role="status">{resumeHint}</p>}
      <div className="ory-title-foot">
        <span>WASD move</span><span>Drag look</span><span>E interact</span><span>M map</span>
      </div>
    </section>
  )
}

const TYPES: { id: AvatarType; label: string; icon: string }[] = [
  { id: 'human', label: 'Human', icon: '◉' },
  { id: 'elf', label: 'Elf', icon: '◈' },
  { id: 'cat', label: 'Cat', icon: '◕' },
  { id: 'dog', label: 'Dog', icon: '◒' },
]

const SKINS = ['#F0C9A8', '#D9A57E', '#A9714B', '#6E432C', '#3D261B', '#C8B8D9']
const ACCENTS = ['#6C5CE7', '#D8B98A', '#7FBFA8', '#E08AA8', '#B49AE0', '#E0A86A']
const HAIR_COLORS = ['#2F2620', '#6B4A2F', '#A9714B', '#C9A24A', '#8A8F98', '#6E2B35']
const EYE_COLORS = ['#33241A', '#12151D', '#3F5A4A', '#2E4A6B', '#6B6F76']
const FACE_TONES = [
  { label: 'Natural', value: undefined as string | undefined },
  { label: 'Rose', value: '#D98F8F' },
  { label: 'Warm', value: '#E0A98A' },
  { label: 'Olive', value: '#B9A27E' },
]

const hex = (value: string) => Number.parseInt(value.replace('#', ''), 16) || 0

export interface AvatarSaveInput {
  name: string
  type: AvatarType
  primary: string
  secondary: string
  spec: AvatarModelSpec
  photoDataUrl?: string | null
}

export function AvatarScreen({
  initialName, initialType, initialPrimary, initialSecondary, onSave, onBack,
  initialHeight = 1, initialBuild = 1, initialSpec = null, onPreviewLook, onPreviewAvatar,
}: {
  initialName: string
  initialType: AvatarType
  initialPrimary: string
  initialSecondary: string
  onSave: (input: AvatarSaveInput) => Promise<void>
  onBack: () => void
  initialHeight?: number
  initialBuild?: number
  /** Saved body spec (Priority 2): every control below edits this one body. */
  initialSpec?: AvatarModelSpec | null
  onScaleChange?: (height: number, build: number) => void
  onPreviewLook?: (look: Look | null) => void
  onPreviewAvatar?: (patch: { type: AvatarType; primary: number; secondary: number; modelSpec?: AvatarModelSpec | null }) => void
}) {
  const [name, setName] = useState(initialName || 'Mira')
  const [type, setType] = useState<AvatarType>(initialType)
  // The one saved body. Legacy device-local height/build folds into the spec
  // on first save (initialHeight/initialBuild only seed a spec-less start).
  const [spec, setSpec] = useState<AvatarModelSpec>(() => withManualAvatarSpec(
    initialSpec,
    initialSpec ? {} : {
      height_m: 1.72 * initialHeight, build: initialBuild,
      top: initialPrimary, accent: initialSecondary,
    },
  ))
  const [primary, setPrimary] = useState(() => spec.palette.top)
  const [secondary, setSecondary] = useState(() => spec.palette.accent)
  const [history, setHistory] = useState<AvatarHistory>(() => emptyAvatarHistory())
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [starterId, setStarterId] = useState<string | null>(null)
  const [tape, setTape] = useState<Partial<Record<TapeZone, string>>>({})
  const face = spec.face ?? DEFAULT_AVATAR_FACE
  // Live 3D preview: every edit also updates the world avatar turntable.
  const preview = (patch: { type: AvatarType; primary: number; secondary: number; modelSpec?: AvatarModelSpec | null }) =>
    onPreviewAvatar?.(patch)
  const showSpec = (next: AvatarModelSpec) => {
    setSpec(next)
    setPrimary(next.palette.top)
    setSecondary(next.palette.accent)
    preview({ type, primary: hex(next.palette.top), secondary: hex(next.palette.accent), modelSpec: next })
  }
  const applySpec = (next: AvatarModelSpec) => {
    setHistory(current => recordAvatarHistory(current, spec))
    showSpec(next)
  }
  const undo = () => {
    const result = undoAvatarHistory(history, spec)
    setHistory(result.history)
    showSpec(result.spec)
  }
  const redo = () => {
    const result = redoAvatarHistory(history, spec)
    setHistory(result.history)
    showSpec(result.spec)
  }
  const patchSpec = (patch: ManualAvatarPatch) => applySpec(withManualAvatarSpec(spec, patch))
  const applyTape = () => {
    const measurements = tapeMeasurementPatch(tape)
    if (!measurements) {
      setError('Enter at least one tape measurement in its allowed range.')
      return
    }
    const patch = bodySpecPatchFromMeasurements({
      height_cm: spec.body.height_m * 100,
      ...measurements,
    })
    if (!Object.keys(patch).length) {
      setError('Those measurements did not change the body.')
      return
    }
    patchSpec(patch)
    setError('')
  }
  const pickType = (next: AvatarType) => {
    setType(next)
    preview({ type: next, primary: hex(primary), secondary: hex(secondary), modelSpec: spec })
  }
  const pickSkin = (next: string) => patchSpec({ skin: next })
  const pickPrimary = (next: string) => { setPrimary(next); patchSpec({ top: next }) }
  const pickSecondary = (next: string) => { setSecondary(next); patchSpec({ accent: next }) }

  const submit = async () => {
    if (!name.trim()) return setError('Give your avatar a name.')
    setSaving(true)
    setError('')
    try {
      const hasReplica = Boolean(spec.reconstruction || spec.glb_url)
      await onSave({ name: name.trim(), type, primary, secondary, spec, photoDataUrl: hasReplica ? null : undefined })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the avatar.')
    } finally {
      setSaving(false)
    }
  }

  const slider = (label: string, value: number, min: number, max: number, step: number, apply: (v: number) => void) => (
    <fieldset>
      <legend>{label} · {value.toFixed(2)}</legend>
      <input type="range" min={min} max={max} step={step} value={value}
        aria-label={label}
        onChange={event => apply(Number(event.target.value))} />
    </fieldset>
  )

  return (
    <section className="ory-avatar-create">
      <div className="ory-avatar-preview">
        <small>Your one persistent avatar — live in the Lane, turning as you style it</small>
      </div>
      <div className="ory-avatar-form">
        <p className="ory-eyebrow">Create your ORVYNE self</p>
        <h2>Who walks the Lane?</h2>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" onClick={undo} disabled={!history.past.length}>Undo</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={redo} disabled={!history.future.length}>Redo</button>
        </div>
        <label>
          <span>Name</span>
          <input value={name} maxLength={24} onChange={event => setName(event.target.value)} />
        </label>
        <fieldset>
          <legend>Form</legend>
          <div className="ory-chip-row">
            {TYPES.map(item => (
              <button key={item.id} type="button" className={type === item.id ? 'active' : ''} onClick={() => pickType(item.id)}>
                <span aria-hidden>{item.icon}</span>{item.label}
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Skin · Top · Accent</legend>
          <div className="ory-swatch-row" role="group" aria-label="Skin">
            {SKINS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={spec.palette.skin.toLowerCase() === color.toLowerCase() ? 'active' : ''} onClick={() => pickSkin(color)} aria-label={`Skin ${color}`} />
            ))}
          </div>
          <div className="ory-swatch-row" role="group" aria-label="Top colour">
            {ACCENTS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={primary.toLowerCase() === color.toLowerCase() ? 'active' : ''} onClick={() => pickPrimary(color)} aria-label={`Top ${color}`} />
            ))}
          </div>
          <div className="ory-swatch-row" role="group" aria-label="Accent">
            {ACCENTS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={secondary.toLowerCase() === color.toLowerCase() ? 'active' : ''} onClick={() => pickSecondary(color)} aria-label={`Accent ${color}`} />
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Hair</legend>
          <div className="ory-chip-row">
            {(['short', 'medium', 'long'] as const).map(style => (
              <button key={style} type="button" className={spec.hair.style === style ? 'active' : ''} onClick={() => patchSpec({ hairStyle: style })}>{style}</button>
            ))}
          </div>
          <div className="ory-swatch-row" role="group" aria-label="Hair colour">
            {HAIR_COLORS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={spec.hair.color.toLowerCase() === color.toLowerCase() ? 'active' : ''} onClick={() => patchSpec({ hairColor: color })} aria-label={`Hair ${color}`} />
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Face</legend>
          <div className="ory-chip-row" role="group" aria-label="Brows">
            {(['soft', 'strong', 'arched'] as const).map(brow => (
              <button key={brow} type="button" className={face.brow === brow ? 'active' : ''} onClick={() => patchSpec({ face: { brow } })}>{brow} brows</button>
            ))}
          </div>
          <div className="ory-chip-row" role="group" aria-label="Mouth">
            {(['soft', 'full', 'wide'] as const).map(mouth => (
              <button key={mouth} type="button" className={face.mouth === mouth ? 'active' : ''} onClick={() => patchSpec({ face: { mouth } })}>{mouth} mouth</button>
            ))}
          </div>
          <div className="ory-swatch-row" role="group" aria-label="Eye colour">
            {EYE_COLORS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={face.eye_color.toLowerCase() === color.toLowerCase() ? 'active' : ''} onClick={() => patchSpec({ face: { eye_color: color } })} aria-label={`Eyes ${color}`} />
            ))}
          </div>
          <label className="ory-settings-row">
            <span>Blush</span>
            <input type="checkbox" checked={face.blush} onChange={event => patchSpec({ face: { blush: event.target.checked } })} />
          </label>
        </fieldset>
        {slider('Nose', face.nose_scale, 0.8, 1.3, 0.05, v => patchSpec({ face: { nose_scale: v } }))}
        <fieldset>
          <legend>Cheek &amp; jaw detail</legend>
          <div className="ory-swatch-row" role="group" aria-label="Cheek and jaw tone">
            {FACE_TONES.map(tone => (
              <button
                key={tone.label}
                type="button"
                style={{ background: tone.value ?? '#e8b899' }}
                className={(face.cheek_color ?? undefined) === (tone.value?.toLowerCase() ?? undefined) ? 'active' : ''}
                onClick={() => patchSpec({ face: { cheek_color: tone.value, jaw_color: tone.value } })}
                aria-label={`Cheek and jaw tone ${tone.label}`}
              >{tone.label}</button>
            ))}
          </div>
          <label className="ory-settings-row">
            <span>Jaw definition</span>
            <input type="checkbox" checked={face.jaw_definition === true} onChange={event => patchSpec({ face: { jaw_definition: event.target.checked } })} />
          </label>
        </fieldset>
        <fieldset>
          <legend>Body preset</legend>
          <div className="ory-chip-row">
            {BODY_PRESETS.map(preset => (
              <button key={preset.id} type="button" className={presetMatches(preset, spec.body) ? 'active' : ''} onClick={() => patchSpec(presetPatch(preset))}>
                {preset.label}
              </button>
            ))}
          </div>
        </fieldset>
        {slider('Height (m)', spec.body.height_m, 1.4, 2.1, 0.01, v => patchSpec({ height_m: v }))}
        {slider('Build', spec.body.build, 0.8, 1.25, 0.01, v => patchSpec({ build: v }))}
        {slider('Shoulders', spec.body.shoulder_width, 0.8, 1.25, 0.01, v => patchSpec({ shoulderWidth: v }))}
        {slider('Head', spec.body.head_scale, 0.85, 1.2, 0.01, v => patchSpec({ headScale: v }))}
        {slider('Legs', spec.body.leg_length, 0.85, 1.2, 0.01, v => patchSpec({ legLength: v }))}
        <fieldset>
          <legend>Tape measurements</legend>
          <p className="ory-note">Optional: type what a tape says and fold it into the body controls above. Blanks are ignored.</p>
          <div className="ory-row">
            {TAPE_ZONES.map(zone => (
              <label key={zone.key}>
                <span>{zone.label} (cm)</span>
                <input
                  type="number" min={zone.min} max={zone.max} step={0.1}
                  value={tape[zone.key] ?? ''}
                  onChange={event => setTape(current => ({ ...current, [zone.key]: event.target.value }))}
                  aria-label={`${zone.label} measurement in centimetres`}
                />
              </label>
            ))}
            <button type="button" className="ory-btn ory-btn--ghost" onClick={applyTape}>
              Use measurements
            </button>
          </div>
        </fieldset>
        <p className="ory-note">Body, skin, hair and face save to your ORVYNE identity — the same body in the Lane, wardrobe, fitting room, jewellery and visits.</p>
        <PhotoAvatarFlow
          initialSpec={initialSpec}
          onApply={next => applySpec(next)}
        />
        <fieldset>
          <legend>Starter look</legend>
          <div className="ory-chip-row">
            <button type="button" className={starterId === null ? 'active' : ''}
              onClick={() => { setStarterId(null); onPreviewLook?.(null) }}>Everyday</button>
            {STARTER_LOOKS.map(item => (
              <button key={item.id} type="button" className={starterId === item.id ? 'active' : ''}
                onClick={() => { setStarterId(item.id); onPreviewLook?.(item) }}>{item.name}</button>
            ))}
          </div>
        </fieldset>
        {error && <p className="ory-error" role="alert">{error}</p>}
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onBack}>Back</button>
          <button type="button" className="ory-btn ory-btn--primary" onClick={() => void submit()} disabled={saving}>
            {saving ? 'Saving…' : 'Enter ORVYNE'}
          </button>
        </div>
        <input type="hidden" value={`${type}-${hex(primary)}-${hex(secondary)}`} readOnly />
      </div>
    </section>
  )
}

export function SettingsPanel({
  soundOn = true,
  onToggleSound,
  qualityTier = 'auto',
  effectiveTier = null,
  onQualityTier,
  lunaVoice,
  onLunaVoice,
  onTestLunaVoice,
  audioSettings,
  onAudioSettings,
  gameSettings,
  onGameSettings,
  iconModeUnlocked = false,
  onUpdateAvatar,
  isGuest = false,
  onSignOut,
  onDownloadData,
  onDeleteAvatar,
  onDeleteAccount,
  onChangePassword,
  onListSessions,
  onRevokeSession,
  onClearGuestSave,
}: {
  soundOn?: boolean
  onToggleSound?: (on: boolean) => void
  qualityTier?: QualityTier
  effectiveTier?: EffectiveTier | null
  onQualityTier?: (tier: QualityTier) => void
  lunaVoice?: LunaVoiceSettings
  onLunaVoice?: (settings: LunaVoiceSettings) => void
  onTestLunaVoice?: () => void
  audioSettings?: AudioSettings
  onAudioSettings?: (settings: AudioSettings) => void
  gameSettings?: GameSettings
  onGameSettings?: (settings: GameSettings) => void
  iconModeUnlocked?: boolean
  onUpdateAvatar?: () => void
  isGuest?: boolean
  onSignOut?: () => void
  onDownloadData?: () => Promise<void>
  onDeleteAvatar?: () => Promise<void>
  onDeleteAccount?: () => Promise<void>
  onChangePassword?: (currentPassword: string, newPassword: string) => Promise<void>
  onListSessions?: () => Promise<AccountSession[]>
  onRevokeSession?: (sessionId: string) => Promise<void>
  onClearGuestSave?: () => void
} = {}) {
  const game = sanitiseGameSettings(gameSettings)
  const setGame = (patch: Partial<GameSettings>) =>
    onGameSettings?.(sanitiseGameSettings({ ...game, ...patch }))
  const audio = sanitiseAudioSettings(audioSettings)
  const setBus = (bus: 'music' | 'ambience' | 'sfx', patch: { on?: boolean; volume?: number }) =>
    onAudioSettings?.(sanitiseAudioSettings({ ...audio, [bus]: { ...audio[bus], ...patch } }))
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([])
  const voiceSupported = lunaVoiceSupported()
  useEffect(() => {
    if (!voiceSupported) return
    const refresh = () => setVoices(listLunaVoices())
    refresh()
    globalThis.speechSynthesis?.addEventListener?.('voiceschanged', refresh)
    return () => globalThis.speechSynthesis?.removeEventListener?.('voiceschanged', refresh)
  }, [voiceSupported])
  const voice = sanitiseLunaVoice(lunaVoice)
  const updateVoice = (patch: Partial<LunaVoiceSettings>) =>
    onLunaVoice?.(sanitiseLunaVoice({ ...voice, ...patch }))
  // R2 E1 full remap: capture-next-key per action (Escape cancels, a key
  // already bound elsewhere is refused with a note — never silently stolen).
  const [capturingBind, setCapturingBind] = useState<string | null>(null)
  const [bindNote, setBindNote] = useState('')
  const [confirming, setConfirming] = useState<'avatar' | 'account' | null>(null)
  const [accountBusy, setAccountBusy] = useState(false)
  const [accountMessage, setAccountMessage] = useState('')
  const [accountError, setAccountError] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmNewPassword, setConfirmNewPassword] = useState('')
  const [sessions, setSessions] = useState<AccountSession[] | null>(null)
  const [sessionsBusy, setSessionsBusy] = useState(false)
  const loadSessions = async () => {
    if (!onListSessions) return
    setSessionsBusy(true)
    setAccountError('')
    try {
      setSessions(await onListSessions())
    } catch (err) {
      setAccountError(err instanceof Error ? err.message : 'Devices could not be loaded right now.')
    } finally {
      setSessionsBusy(false)
    }
  }
  useEffect(() => {
    if (!isGuest && onListSessions) void loadSessions()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isGuest, onListSessions])
  const revokeOne = async (sessionId: string) => {
    if (!onRevokeSession) return
    setSessionsBusy(true)
    setAccountError('')
    setAccountMessage('')
    try {
      await onRevokeSession(sessionId)
      setSessions(prev => prev ? prev.map(s => s.session_id === sessionId ? { ...s, status: 'revoked' } : s) : prev)
      setAccountMessage('That device is signed out.')
    } catch (err) {
      setAccountError(err instanceof Error ? err.message : 'That device could not be signed out.')
    } finally {
      setSessionsBusy(false)
    }
  }
  const revokeOthers = async () => {
    if (!onRevokeSession || !sessions) return
    const targets = sessions.filter(s => s.status === 'active' && !s.current)
    if (!targets.length) return
    setSessionsBusy(true)
    setAccountError('')
    setAccountMessage('')
    const revokedIds = new Set<string>()
    try {
      for (const session of targets) {
        await onRevokeSession(session.session_id)
        revokedIds.add(session.session_id)
      }
      setAccountMessage(revokedIds.size === 1 ? '1 other device is signed out.' : `${revokedIds.size} other devices are signed out.`)
    } catch (err) {
      setAccountError(err instanceof Error ? err.message : 'Not every device could be signed out.')
    } finally {
      setSessions(prev => prev ? prev.map(s => revokedIds.has(s.session_id) ? { ...s, status: 'revoked' } : s) : prev)
      setSessionsBusy(false)
    }
  }
  const runAccountAction = async (action: () => Promise<void>) => {
    setAccountBusy(true)
    setAccountError('')
    setAccountMessage('')
    try {
      await action()
    } catch (err) {
      setAccountError(err instanceof Error ? err.message : 'That could not be completed right now. Please try again.')
    } finally {
      setAccountBusy(false)
    }
  }
  const BIND_ROWS: { field: keyof GameSettings; label: string }[] = [
    { field: 'bindForward', label: 'Move forward' },
    { field: 'bindBack', label: 'Move back' },
    { field: 'bindLeft', label: 'Move left' },
    { field: 'bindRight', label: 'Move right' },
    { field: 'bindJump', label: 'Jump' },
    { field: 'bindSprint', label: 'Sprint' },
    { field: 'bindCrouch', label: 'Crouch' },
    { field: 'bindPhoto', label: 'Photo mode' },
    { field: 'bindFirstPerson', label: 'First-person camera' },
    { field: 'bindAutopilot', label: 'Driving autopilot' },
    { field: 'bindResetLook', label: 'Reset look' },
  ]
  useEffect(() => {
    if (!capturingBind) return
    const field = capturingBind as keyof GameSettings
    const onKey = (event: KeyboardEvent) => {
      event.preventDefault()
      event.stopPropagation()
      if (event.key === 'Escape') { setCapturingBind(null); return }
      if (['Control', 'Alt', 'Meta'].includes(event.key)) return
      const key = event.key.toLowerCase()
      const others = BIND_ROWS.filter(row => row.field !== field)
      const clash = others.find(row => String(game[row.field]).toLowerCase() === key)
      if (clash || key === game.interactKey) {
        setBindNote(`${bindLabel(key)} is already used for ${clash ? clash.label : 'Interact'} — binding kept.`)
      } else {
        setGame({ [field]: key } as Partial<GameSettings>)
        setBindNote('')
      }
      setCapturingBind(null)
    }
    globalThis.addEventListener('keydown', onKey, { capture: true })
    return () => globalThis.removeEventListener('keydown', onKey, { capture: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [capturingBind, game])
  return (
    <div className="ory-settings">
      {onUpdateAvatar && (
        <section aria-label="Avatar photo update">
          <h3>Avatar</h3>
          <p className="ory-note">Retake or update your photo-replica avatar any time; your current avatar stays saved if you cancel.</p>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onUpdateAvatar}>Update avatar from photo</button>
        </section>
      )}
      <h3>Sound</h3>
      <label className="ory-sound-toggle">
        <input
          type="checkbox"
          checked={soundOn}
          onChange={event => onToggleSound?.(event.target.checked)}
        />
        <span>Lane sounds (chimes, interactions)</span>
      </label>
      <p className="ory-note">Synthesised in your browser — no audio files, nothing uploaded.</p>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={audio.music.on}
          onChange={event => setBus('music', { on: event.target.checked })} />
        <span>Adaptive music (calm Lane, upbeat shop, dreamy night)</span>
      </label>
      <label className="ory-settings-row">
        <span>Music volume · {Math.round(audio.music.volume * 100)}%</span>
        <input type="range" min={0} max={1} step={0.05} value={audio.music.volume}
          disabled={!audio.music.on}
          onChange={event => setBus('music', { volume: Number(event.target.value) })} />
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={audio.ambience.on}
          onChange={event => setBus('ambience', { on: event.target.checked })} />
        <span>Ambience (soft air, rain on the Lane, café chatter)</span>
      </label>
      <label className="ory-settings-row">
        <span>Ambience volume · {Math.round(audio.ambience.volume * 100)}%</span>
        <input type="range" min={0} max={1} step={0.05} value={audio.ambience.volume}
          disabled={!audio.ambience.on}
          onChange={event => setBus('ambience', { volume: Number(event.target.value) })} />
      </label>
      <label className="ory-settings-row">
        <span>SFX volume · {Math.round(audio.sfx.volume * 100)}%</span>
        <input type="range" min={0} max={1} step={0.05} value={audio.sfx.volume}
          disabled={!audio.sfx.on}
          onChange={event => setBus('sfx', { volume: Number(event.target.value) })} />
      </label>
      <h3>Game</h3>
      <label className="ory-settings-row">
        <span>Resolution scale</span>
        <select value={game.resolutionScale} aria-label="Resolution scale"
          onChange={event => setGame({ resolutionScale: Number(event.target.value) })}>
          <option value={1}>1× (fastest)</option>
          <option value={1.5}>1.5×</option>
          <option value={2}>Up to 2× (quality tier cap)</option>
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Field of view · {game.baseFov}°</span>
        <input type="range" min={50} max={75} step={1} value={game.baseFov} aria-label="Base field of view"
          onChange={event => setGame({ baseFov: Number(event.target.value) })} />
      </label>
      <label className="ory-settings-row">
        <span>Look sensitivity · {game.sensitivity.toFixed(1)}×</span>
        <input type="range" min={0.4} max={2.2} step={0.1} value={game.sensitivity} aria-label="Look sensitivity"
          onChange={event => setGame({ sensitivity: Number(event.target.value) })} />
      </label>
      <label className="ory-settings-row">
        <span>Interact key</span>
        <select value={game.interactKey} aria-label="Interact key"
          onChange={event => setGame({ interactKey: event.target.value })}>
          <option value="e">E</option>
          <option value="f">F</option>
        </select>
      </label>
      <h3>Keyboard</h3>
      <p className="ory-note">Click Rebind, then press a key. Arrow keys always work for movement too. Esc cancels.</p>
      {BIND_ROWS.map(row => (
        <div key={row.field} className="ory-settings-row">
          <span>{row.label}</span>
          <button
            type="button" className="ory-btn ory-btn--ghost"
            aria-label={`Rebind ${row.label}`}
            onClick={() => { setBindNote(''); setCapturingBind(row.field) }}
          >
            {capturingBind === row.field ? 'Press a key…' : bindLabel(String(game[row.field]))}
          </button>
        </div>
      ))}
      {bindNote && <p className="ory-note" role="status">{bindNote}</p>}
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.captions}
          onChange={event => setGame({ captions: event.target.checked })} />
        <span>Captions for key sounds (chimes, weather)</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.southpaw}
          onChange={event => setGame({ southpaw: event.target.checked })} />
        <span>Southpaw gamepad (move right stick, look left)</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.subtitles}
          onChange={event => setGame({ subtitles: event.target.checked })} />
        <span>Subtitles for Luna and neighbour speech</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.reduceMotion}
          onChange={event => setGame({ reduceMotion: event.target.checked })} />
        <span>Reduce motion (camera bob / non-essential animation)</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.reduceFlash}
          onChange={event => setGame({ reduceFlash: event.target.checked })} />
        <span>Reduce flashes (disable lightning/strobe effects)</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.muteAudio}
          onChange={event => setGame({ muteAudio: event.target.checked })} />
        <span>Mute all audio</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.iconMode} disabled={!iconModeUnlocked}
          onChange={event => setGame({ iconMode: event.target.checked })} />
        <span>Icon Mode (NG+) — the set-completing chapter pays double XP</span>
      </label>
      {!iconModeUnlocked && (
        <p className="ory-note">Icon Mode unlocks after “Lane Icon”, the season finale — it revisits chapters, never replaces them.</p>
      )}
      <label className="ory-settings-row">
        <span>Text size · {game.textScale}%</span>
        <input type="range" min={90} max={130} step={5} value={game.textScale} aria-label="Text size"
          onChange={event => setGame({ textScale: Number(event.target.value) })} />
      </label>
      <h3>Graphics</h3>
      <label className="ory-settings-row">
        <span>Quality</span>
        <select
          value={qualityTier}
          onChange={event => onQualityTier?.(event.target.value as QualityTier)}
          aria-label="Graphics quality"
        >
          <option value="auto">Auto (recommended)</option>
          <option value="low">Low — fastest</option>
          <option value="medium">Medium</option>
          <option value="high">High — glow & grain</option>
        </select>
      </label>
      <p className="ory-note">
        {effectiveTier
          ? `Currently running at ${effectiveTier}. If the device slows down, effects step down automatically.`
          : 'Auto eases effects down if the device slows down, so the Lane stays smooth.'}
      </p>
      <h3>Luna’s voice</h3>
      {voiceSupported ? (
        <>
          <label className="ory-sound-toggle">
            <input
              type="checkbox"
              checked={voice.enabled}
              onChange={event => updateVoice({ enabled: event.target.checked })}
            />
            <span>Speak Luna’s lines aloud</span>
          </label>
          <label className="ory-settings-row">
            <span>Voice</span>
            <select
              value={voice.voiceURI}
              onChange={event => updateVoice({ voiceURI: event.target.value })}
              aria-label="Luna voice"
              disabled={!voice.enabled}
            >
              <option value="">Device default</option>
              {voices.map(item => (
                <option key={item.voiceURI} value={item.voiceURI}>
                  {item.name} ({item.lang})
                </option>
              ))}
            </select>
          </label>
          <label className="ory-settings-row">
            <span>Pitch · {voice.pitch.toFixed(2)}</span>
            <input type="range" min={0.5} max={1.5} step={0.05} value={voice.pitch}
              disabled={!voice.enabled}
              onChange={event => updateVoice({ pitch: Number(event.target.value) })} />
          </label>
          <label className="ory-settings-row">
            <span>Speed · {voice.rate.toFixed(2)}</span>
            <input type="range" min={0.7} max={1.3} step={0.05} value={voice.rate}
              disabled={!voice.enabled}
              onChange={event => updateVoice({ rate: Number(event.target.value) })} />
          </label>
          <label className="ory-settings-row">
            <span>Volume · {Math.round(voice.volume * 100)}%</span>
            <input type="range" min={0} max={1} step={0.05} value={voice.volume}
              disabled={!voice.enabled}
              onChange={event => updateVoice({ volume: Number(event.target.value) })} />
          </label>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onTestLunaVoice?.()}>
            Hear Luna
          </button>
          <p className="ory-note">Text always stays on screen. Voices come from your own device — nothing is recorded or uploaded.</p>
        </>
      ) : (
        <p className="ory-note">This browser has no speech voices installed, so Luna can’t speak aloud here. Her text lines are unaffected.</p>
      )}
      <h3>Controls</h3>
      <dl>
        <div><dt>Move</dt><dd>W A S D / arrow keys / touch</dd></div>
        <div><dt>Look</dt><dd>Drag the world</dd></div>
        <div><dt>Sprint</dt><dd>Shift</dd></div>
        <div><dt>Interact</dt><dd>E or the prompt</dd></div>
        <div><dt>Gamepad</dt><dd>Left stick move · right stick look · bottom button interact · right trigger sprint</dd></div>
        <div><dt>First-person / Photo</dt><dd>V first-person · P photo mode (drag aim, WASD pan, wheel zoom)</dd></div>
        <div><dt>Driving</dt><dd>Enter car with E near it · T autopilot to your mission</dd></div>
        <div><dt>Debug (dev)</dt><dd>F9 overlay · time scrubber in the overlay</dd></div>
        <div><dt>Menu</dt><dd>Tab / L or the side bar</dd></div>
      </dl>
      <h3>Accessibility</h3>
      <label className="ory-settings-row">
        <span>Colour vision simulation</span>
        <select value={game.colourBlind} aria-label="Colour vision simulation"
          onChange={event => setGame({ colourBlind: event.target.value as GameSettings['colourBlind'] })}>
          <option value="none">None</option>
          <option value="protan">Protanopia</option>
          <option value="deutan">Deuteranopia</option>
          <option value="tritan">Tritanopia</option>
        </select>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.dyslexiaFont}
          onChange={event => setGame({ dyslexiaFont: event.target.checked })} />
        <span>Dyslexia-friendly type</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.oneHanded}
          onChange={event => setGame({ oneHanded: event.target.checked })} />
        <span>One-handed touch controls (right thumb)</span>
      </label>
      <label className="ory-sound-toggle">
        <input type="checkbox" checked={game.highContrast}
          onChange={event => setGame({ highContrast: event.target.checked })} />
        <span>High contrast</span>
      </label>
      <h3>Access</h3>
      <p>Reduced motion is respected through the system setting. No flashing, energy timers, loot boxes or real-money purchases.</p>
      <h3>Privacy</h3>
      <p>Uploaded clothes and photos are never sold, lent or published without explicit opt-in. This slice uses only local procedural assets.</p>
      <h3>Account &amp; data</h3>
      {isGuest ? (
        <>
          <p className="ory-note">You are playing as a guest — your avatar and progress live only in this browser.</p>
          {onClearGuestSave && (
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy}
              onClick={() => void runAccountAction(async () => {
                onClearGuestSave()
                setAccountMessage('Guest save cleared on this device.')
              })}
            >
              Clear guest save on this device
            </button>
          )}
        </>
      ) : (
        <>
          <p className="ory-note">
            Deleting your avatar removes your source photos, textures and generated 3D models.
            Deleting your account permanently erases your ORVYNE profile, avatar, home, wardrobe,
            wallet, memories and social records on the gateway.
          </p>
          <div className="ory-row">
            {onSignOut && (
              <button type="button" className="ory-btn ory-btn--ghost" onClick={onSignOut}>Sign out</button>
            )}
            {onDownloadData && (
              <button
                type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy}
                onClick={() => void runAccountAction(async () => {
                  await onDownloadData()
                  setAccountMessage('Your data export was downloaded as a JSON file.')
                })}
              >
                Download my data
              </button>
            )}
            {onDeleteAvatar && confirming !== 'avatar' && (
              <button
                type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy}
                onClick={() => { setConfirming('avatar'); setAccountError(''); setAccountMessage('') }}
              >
                Delete avatar &amp; photos…
              </button>
            )}
            {onDeleteAvatar && confirming === 'avatar' && (
              <>
                <button
                  type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy}
                  onClick={() => void runAccountAction(async () => {
                    await onDeleteAvatar()
                    setConfirming(null)
                    setAccountMessage('Avatar photos and generated models were deleted.')
                  })}
                >
                  Confirm: delete avatar &amp; photos
                </button>
                <button type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy} onClick={() => setConfirming(null)}>
                  Cancel
                </button>
              </>
            )}
            {onDeleteAccount && confirming !== 'account' && (
              <button
                type="button" className="ory-btn" disabled={accountBusy}
                onClick={() => { setConfirming('account'); setAccountError(''); setAccountMessage('') }}
              >
                Delete account…
              </button>
            )}
            {onDeleteAccount && confirming === 'account' && (
              <>
                <button
                  type="button" className="ory-btn ory-btn--primary" disabled={accountBusy}
                  onClick={() => void runAccountAction(async () => {
                    await onDeleteAccount()
                  })}
                >
                  {accountBusy ? 'Deleting…' : 'Confirm: permanently delete my account'}
                </button>
                <button type="button" className="ory-btn ory-btn--ghost" disabled={accountBusy} onClick={() => setConfirming(null)}>
                  Cancel
                </button>
              </>
            )}
          </div>
          {confirming === 'account' && (
            <p className="ory-note" role="alert">
              This cannot be undone. If you are sure, confirm above — you will be signed out immediately.
            </p>
          )}
          {onListSessions && sessions && (
            <div className="ory-sessions">
              <h4>Devices &amp; sessions</h4>
              <p className="ory-note">Devices signed in to this account. Signing one out ends its session at once.</p>
              <ul className="ory-session-list">
                {sessions.map(session => (
                  <li key={session.session_id} className="ory-session-row">
                    <div>
                      <strong>{describeDevice(session.device_info?.user_agent)}</strong>
                      {session.current && <span className="ory-session-badge">This device</span>}
                      <span className="ory-session-meta">
                        {session.status === 'active' ? 'Active' : session.status === 'revoked' ? 'Signed out' : session.status === 'expired' ? 'Expired' : session.status}
                        {' · '}Last active {formatSessionTime(session.last_activity_at ?? session.created_at)}
                      </span>
                    </div>
                    {session.status === 'active' && !session.current && onRevokeSession && (
                      <button
                        type="button" className="ory-btn ory-btn--ghost" disabled={sessionsBusy}
                        onClick={() => void revokeOne(session.session_id)}
                      >
                        Sign out
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {onRevokeSession && sessions.some(s => s.status === 'active' && !s.current) && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={sessionsBusy} onClick={() => void revokeOthers()}>
                  Sign out other devices
                </button>
              )}
            </div>
          )}
          {onChangePassword && (
            <div className="ory-password-change">
              <h4>Change password</h4>
              <label>
                <span>Current password</span>
                <input type="password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} autoComplete="current-password" />
              </label>
              <label>
                <span>New password (at least 8 characters)</span>
                <input type="password" value={newPassword} onChange={event => setNewPassword(event.target.value)} autoComplete="new-password" />
              </label>
              <label>
                <span>Confirm new password</span>
                <input type="password" value={confirmNewPassword} onChange={event => setConfirmNewPassword(event.target.value)} autoComplete="new-password" />
              </label>
              <button
                type="button" className="ory-btn ory-btn--ghost"
                disabled={accountBusy || !currentPassword || !newPassword}
                onClick={() => void runAccountAction(async () => {
                  if (newPassword.length < 8) throw new Error('Use at least 8 characters for your new password.')
                  if (newPassword !== confirmNewPassword) throw new Error('The two new passwords do not match.')
                  await onChangePassword(currentPassword, newPassword)
                  setCurrentPassword('')
                  setNewPassword('')
                  setConfirmNewPassword('')
                  setAccountMessage('Password changed. Other devices are signed out.')
                })}
              >
                {accountBusy ? 'Saving…' : 'Change password'}
              </button>
            </div>
          )}
          {accountMessage && <p className="ory-note" role="status">{accountMessage}</p>}
          {accountError && <p className="ory-error" role="alert">{accountError}</p>}
        </>
      )}
    </div>
  )
}


/** Arrival card over the living doorway scene (Pack 2, F2.6). */
export function ArrivalScreen({ onEnter }: { onEnter: () => void }) {
  return (
    <div className="ory-arrival">
      <div className="ory-arrival-card">
        <p className="ory-eyebrow">Home · ORVYNE Lane</p>
        <h2>You made it.</h2>
        <p>Your suitcase is by the door. Luna settles onto your shoulder and the mirror catches the morning light.</p>
        <div className="ory-luna-card"><span aria-hidden>❋</span><p>Welcome home. Pick a look at the mirror — Ines at Studio 12 asked for warm neutrals, smart casual.</p></div>
        <button type="button" className="ory-btn ory-btn--primary" onClick={onEnter}>Step inside</button>
      </div>
    </div>
  )
}

/** First-mission briefing card over the live Lane (Pack 2, F2.6). */
export function MissionBriefing({ mission, onOpenMission, onExplore }: {
  mission: Mission
  onOpenMission: () => void
  onExplore: () => void
}) {
  const limit = mission.time_limit_seconds ?? 180
  const mins = Math.floor(limit / 60)
  const secs = String(limit % 60).padStart(2, '0')
  return (
    <div className="ory-briefing" role="dialog" aria-label="New mission">
      <div className="ory-briefing-card">
        <p className="ory-eyebrow">Client request · {mission.giver}</p>
        <h2>{mission.title}</h2>
        <p>{mission.description}</p>
        <div className="ory-code">Dress code · {mission.dress_code}</div>
        <p className="ory-note">Present at {mission.location_label}{isTimedMission(mission) ? ` · Time ${mins}:${secs}` : ''}</p>
        <div className="ory-briefing-rewards">
          <span>★ Stars</span><span>⛁ Coins</span><span>✧ Style XP</span><span>▤ Unlock</span>
        </div>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--primary" onClick={onOpenMission}>Open mission</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onExplore}>Explore first</button>
        </div>
      </div>
    </div>
  )
}
