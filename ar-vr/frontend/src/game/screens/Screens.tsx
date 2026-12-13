import { useEffect, useState } from 'react'
import type { AvatarType } from '../avatar/types'
import type { EffectiveTier, QualityTier } from '../world/quality'
import {
  listLunaVoices, lunaVoiceSupported, sanitiseLunaVoice, type LunaVoiceSettings,
} from '../luna/lunaVoice'

export function TitleScreen({
  savedName, onNew, onContinue, onSettings,
}: {
  savedName: string
  onNew: () => void
  onContinue: () => void
  onSettings: () => void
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
        <button type="button" className="ory-btn" onClick={onContinue} disabled={!savedName}>
          Continue{savedName ? ` · ${savedName}` : ''}
        </button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onSettings}>Settings</button>
      </div>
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

const hex = (value: string) => Number.parseInt(value.replace('#', ''), 16) || 0

export function AvatarScreen({
  initialName, initialType, initialPrimary, initialSecondary, onSave, onBack,
}: {
  initialName: string
  initialType: AvatarType
  initialPrimary: string
  initialSecondary: string
  onSave: (input: { name: string; type: AvatarType; primary: string; secondary: string }) => Promise<void>
  onBack: () => void
}) {
  const [name, setName] = useState(initialName || 'Mira')
  const [type, setType] = useState<AvatarType>(initialType)
  const [primary, setPrimary] = useState(initialPrimary)
  const [secondary, setSecondary] = useState(initialSecondary)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const submit = async () => {
    if (!name.trim()) return setError('Give your avatar a name.')
    setSaving(true)
    setError('')
    try {
      await onSave({ name: name.trim(), type, primary, secondary })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the avatar.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="ory-avatar-create">
      <div className="ory-avatar-preview" style={{ background: `radial-gradient(circle at 50% 35%, ${primary}, ${secondary})` }}>
        <div className="ory-avatar-silhouette" style={{ background: secondary }}>
          <span style={{ background: primary }} />
        </div>
        <small>Your one persistent avatar</small>
      </div>
      <div className="ory-avatar-form">
        <p className="ory-eyebrow">Create your ORVYNE self</p>
        <h2>Who walks the Lane?</h2>
        <label>
          <span>Name</span>
          <input value={name} maxLength={24} onChange={event => setName(event.target.value)} />
        </label>
        <fieldset>
          <legend>Form</legend>
          <div className="ory-chip-row">
            {TYPES.map(item => (
              <button key={item.id} type="button" className={type === item.id ? 'active' : ''} onClick={() => setType(item.id)}>
                <span aria-hidden>{item.icon}</span>{item.label}
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Skin</legend>
          <div className="ory-swatch-row">
            {SKINS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={primary === color ? 'active' : ''} onClick={() => setPrimary(color)} aria-label={`Skin ${color}`} />
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Accent</legend>
          <div className="ory-swatch-row">
            {ACCENTS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={secondary === color ? 'active' : ''} onClick={() => setSecondary(color)} aria-label={`Accent ${color}`} />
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
}: {
  soundOn?: boolean
  onToggleSound?: (on: boolean) => void
  qualityTier?: QualityTier
  effectiveTier?: EffectiveTier | null
  onQualityTier?: (tier: QualityTier) => void
  lunaVoice?: LunaVoiceSettings
  onLunaVoice?: (settings: LunaVoiceSettings) => void
  onTestLunaVoice?: () => void
} = {}) {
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
  return (
    <div className="ory-settings">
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
        <div><dt>Menu</dt><dd>Tab / L or the side bar</dd></div>
      </dl>
      <h3>Access</h3>
      <p>Reduced motion is respected through the system setting. No flashing, energy timers, loot boxes or real-money purchases.</p>
      <h3>Privacy</h3>
      <p>Uploaded clothes and photos are never sold, lent or published without explicit opt-in. This slice uses only local procedural assets.</p>
    </div>
  )
}
