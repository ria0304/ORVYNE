import { useEffect, useState } from 'react'
import type { AvatarType } from '../avatar/types'
import type { EffectiveTier, QualityTier } from '../world/quality'
import {
  listLunaVoices, lunaVoiceSupported, sanitiseLunaVoice, type LunaVoiceSettings,
} from '../luna/lunaVoice'
import { sanitiseAudioSettings, type AudioSettings } from '../../lib/audioEngine'
import { sanitiseGameSettings, type GameSettings } from '../settings'
import { STARTER_LOOKS } from '../state/mission'
import type { Look, Mission } from '../state/types'

export function TitleScreen({
  savedName, onNew, onContinue, onSettings, resumeHint,
}: {
  savedName: string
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
        <button type="button" className="ory-btn" onClick={onContinue} disabled={!savedName}>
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

const hex = (value: string) => Number.parseInt(value.replace('#', ''), 16) || 0

export function AvatarScreen({
  initialName, initialType, initialPrimary, initialSecondary, onSave, onBack,
  initialHeight = 1, initialBuild = 1, onScaleChange, onPreviewLook, onPreviewAvatar,
}: {
  initialName: string
  initialType: AvatarType
  initialPrimary: string
  initialSecondary: string
  onSave: (input: { name: string; type: AvatarType; primary: string; secondary: string }) => Promise<void>
  onBack: () => void
  initialHeight?: number
  initialBuild?: number
  onScaleChange?: (height: number, build: number) => void
  onPreviewLook?: (look: Look | null) => void
  onPreviewAvatar?: (patch: { type: AvatarType; primary: number; secondary: number }) => void
}) {
  const [name, setName] = useState(initialName || 'Mira')
  const [type, setType] = useState<AvatarType>(initialType)
  const [primary, setPrimary] = useState(initialPrimary)
  const [secondary, setSecondary] = useState(initialSecondary)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [heightScale, setHeightScale] = useState(initialHeight)
  const [buildScale, setBuildScale] = useState(initialBuild)
  const [starterId, setStarterId] = useState<string | null>(null)
  // Live 3D preview: every picker change also updates the world avatar.
  const preview = (patch: { type: AvatarType; primary: number; secondary: number }) =>
    onPreviewAvatar?.(patch)
  const pickType = (next: AvatarType) => { setType(next); preview({ type: next, primary: hex(primary), secondary: hex(secondary) }) }
  const pickPrimary = (next: string) => { setPrimary(next); preview({ type, primary: hex(next), secondary: hex(secondary) }) }
  const pickSecondary = (next: string) => { setSecondary(next); preview({ type, primary: hex(primary), secondary: hex(next) }) }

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
      <div className="ory-avatar-preview">
        <small>Your one persistent avatar — live in the Lane, turning as you style it</small>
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
              <button key={item.id} type="button" className={type === item.id ? 'active' : ''} onClick={() => pickType(item.id)}>
                <span aria-hidden>{item.icon}</span>{item.label}
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Skin</legend>
          <div className="ory-swatch-row">
            {SKINS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={primary === color ? 'active' : ''} onClick={() => pickPrimary(color)} aria-label={`Skin ${color}`} />
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Accent</legend>
          <div className="ory-swatch-row">
            {ACCENTS.map(color => (
              <button key={color} type="button" style={{ background: color }} className={secondary === color ? 'active' : ''} onClick={() => pickSecondary(color)} aria-label={`Accent ${color}`} />
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Height · {heightScale.toFixed(2)}</legend>
          <input type="range" min={0.9} max={1.1} step={0.01} value={heightScale}
            aria-label="Height preview"
            onChange={event => { const v = Number(event.target.value); setHeightScale(v); onScaleChange?.(v, buildScale) }} />
        </fieldset>
        <fieldset>
          <legend>Build · {buildScale.toFixed(2)}</legend>
          <input type="range" min={0.85} max={1.25} step={0.01} value={buildScale}
            aria-label="Build preview"
            onChange={event => { const v = Number(event.target.value); setBuildScale(v); onScaleChange?.(heightScale, v) }} />
          <p className="ory-note">Height/build preview is kept on this device with your saved look.</p>
        </fieldset>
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
  return (
    <div className="ory-briefing" role="dialog" aria-label="New mission">
      <div className="ory-briefing-card">
        <p className="ory-eyebrow">New mission · {mission.giver}</p>
        <h2>{mission.title}</h2>
        <p>{mission.description}</p>
        <div className="ory-code">Dress code · {mission.dress_code}</div>
        <div className="ory-briefing-rewards">
          <span>★ Stars</span><span>⛁ Coins</span><span>✧ Style XP</span><span>▤ Amber floor lamp</span>
        </div>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--primary" onClick={onOpenMission}>Open mission</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onExplore}>Explore first</button>
        </div>
      </div>
    </div>
  )
}
