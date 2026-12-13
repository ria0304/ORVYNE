import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthProvider, useAuth } from '../lib/auth'
import { audioEngine, loadAudioSettings, moodForContext, playChime, saveAudioSettings, sanitiseAudioSettings, type AudioSettings } from '../lib/audioEngine'
import type { AvatarProps } from './avatar/types'
import { WorldCanvas, type LaneTimeInfo, type NearTarget, type NpcNear } from './world/WorldCanvas'
import { SideBar } from './ui/SideBar'
import { CoinArc, EdgeGlow, Hud } from './ui/Hud'
import { rumbleGamepad } from '../lib/haptics'
import { Drawers } from './ui/Drawers'
import { ArrivalScreen, AvatarScreen, MissionBriefing, TitleScreen } from './screens/Screens'
import { useLookFlow } from './state/useLookFlow'
import { Gate, LoadingPanel } from './screens/AuthScreens'
import { clampPreviewScale } from './world/characterLife'
import {
  acceptMission, loadAvatar, loadGameState, loadOutfit, profileToAvatar, saveAvatar,
} from './net/gameApi'
import { activeMissionFor, locationForMission, locationIdNear, objectiveFor, metersBetween, outfitToLook, STARTER_LOOKS } from './state/mission'
import type { DrawerId, GameState, Look, RewardResult, Screen, StyleTab } from './state/types'
import {
  loadQualityTier, resolveQuality, saveQualityTier,
  type EffectiveTier, type QualityTier,
} from './world/quality'
import {
  loadLunaVoiceSettings, saveLunaVoiceSettings, speakLuna, stopLunaVoice,
  type LunaVoiceSettings,
} from './luna/lunaVoice'

const STUDIO = { x: 0, z: -22 }
const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
const DEFAULT_AVATAR: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }


function GameShell() {
  const { logout } = useAuth()
  const [screen, setScreen] = useState<Screen>('title')
  const [drawer, setDrawer] = useState<DrawerId>(null)
  const [state, setState] = useState<GameState | null>(null)
  const [avatar, setAvatar] = useState<AvatarProps>(DEFAULT_AVATAR)
  const [avatarName, setAvatarName] = useState('')
  const [savedAvatar, setSavedAvatar] = useState(false)
  const [hydrating, setHydrating] = useState(true)
  // Pack 2 preview-only height/build (device-local; sliders in the creator).
  const [previewScale, setPreviewScale] = useState(() => {
    try {
      const raw = globalThis.localStorage?.getItem('ory-avatar-scale')
      const parsed = raw ? JSON.parse(raw) : null
      return clampPreviewScale(parsed?.height, parsed?.build)
    } catch {
      return { height: 1, build: 1 }
    }
  })
  const choosePreviewScale = (height: number, build: number) => {
    const next = clampPreviewScale(height, build)
    setPreviewScale(next)
    try { globalThis.localStorage?.setItem('ory-avatar-scale', JSON.stringify(next)) } catch { /* session-only */ }
  }
  const [starterPreview, setStarterPreview] = useState<Look | null>(null)
  const [look, setLook] = useState<Look | null>(null)
  const [draftLook, setDraftLook] = useState<Look | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<{ rating: GameState['missions'][number]['score']; rewards: RewardResult; giver?: string } | null>(null)
  const [near, setNear] = useState<NearTarget>(null)
  const [previewLook, setPreviewLook] = useState<Look | null>(null)
  const [seatPrompt, setSeatPrompt] = useState<string | null>(null)
  const [seatToggle, setSeatToggle] = useState(0)
  const [npcNear, setNpcNear] = useState<NpcNear | null>(null)
  const [laneTime, setLaneTime] = useState<LaneTimeInfo | null>(null)
  const [styleTab, setStyleTab] = useState<StyleTab>('passport')
  const [morningDay, setMorningDay] = useState<number | null>(null)
  const morningSeenRef = useRef<Set<number>>(new Set())
  // Pack 4 audio buses (music/ambience/sfx); SFX on/off replaces the old toggle.
  const [audioSettings, setAudioSettings] = useState<AudioSettings>(() => loadAudioSettings())
  const soundOn = audioSettings.sfx.on
  const chooseAudioSettings = (next: AudioSettings) => {
    const clean = sanitiseAudioSettings(next)
    setAudioSettings(clean)
    saveAudioSettings(clean)
    audioEngine.applySettings(clean)
  }
  // Pack 4 camera + emote UI state.
  const [cameraMode, setCameraMode] = useState<'follow' | 'first' | 'photo'>('follow')
  const [photoFov, setPhotoFov] = useState(55)
  const [photoToggle, setPhotoToggle] = useState(0)
  const [emoteOpen, setEmoteOpen] = useState(false)
  const [emoteRequest, setEmoteRequest] = useState<{ emote: 'wave' | 'twirl' | 'pose' | 'dance'; nonce: number } | null>(null)
  const emoteNonceRef = useRef(0)
  // Pack 4 reward juice triggers.
  const [coinFlyKey, setCoinFlyKey] = useState(0)
  const [edgeGlowKey, setEdgeGlowKey] = useState(0)
  const handleEmote = (emote: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit') => {
    if (emote === 'sit') setSeatToggle(v => v + 1)
    else { emoteNonceRef.current++; setEmoteRequest({ emote, nonce: emoteNonceRef.current }) }
    setEmoteOpen(false)
    playChime('interact', !soundOn, 0.5)
  }
  const [player, setPlayer] = useState({ x: 0, z: 9, yaw: 0 })
  const [wardrobeVersion, setWardrobeVersion] = useState(0)
  const [briefing, setBriefing] = useState(false)
  const [luna, setLuna] = useState('Welcome home. The mirror is on your left; we have a neighbour to impress.')
  // Pack 2: graphics tier choice + what the governor actually settled on.
  const [qualityTierSel, setQualityTierSel] = useState<QualityTier>(() => loadQualityTier())
  const [effectiveTier, setEffectiveTier] = useState<EffectiveTier | null>(null)
  const [reducedMotion, setReducedMotion] = useState<boolean>(() =>
    typeof globalThis.matchMedia === 'function' && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches)
  // Pack 2: Luna's spoken voice (opt-in, device voices, text stays primary).
  const [lunaVoice, setLunaVoice] = useState<LunaVoiceSettings>(() => loadLunaVoiceSettings())
  const lunaVoiceRef = useRef(lunaVoice)
  lunaVoiceRef.current = lunaVoice
  const prevLunaRef = useRef<string | null>(null)
  const accepted = useRef(false)
  const loaded = useRef(false)

  useEffect(() => {
    if (typeof globalThis.matchMedia !== 'function') return
    const query = globalThis.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = () => setReducedMotion(query.matches)
    query.addEventListener?.('change', onChange)
    return () => query.removeEventListener?.('change', onChange)
  }, [])

  // Speak new Luna lines when voice is on (never the very first line).
  useEffect(() => {
    const prev = prevLunaRef.current
    prevLunaRef.current = luna
    if (prev === null || prev === luna) return
    speakLuna(luna, lunaVoiceRef.current)
  }, [luna])

  // Edge glow when the Codex grows (new achievement discovered).
  const prevUnlockedRef = useRef<number | null>(null)
  useEffect(() => {
    const count = state?.achievements?.filter(a => a.unlocked).length ?? 0
    const prev = prevUnlockedRef.current
    prevUnlockedRef.current = count
    if (prev !== null && count > prev) {
      setEdgeGlowKey(k => k + 1)
      rumbleGamepad('tap')
    }
  }, [state?.achievements])

  const resolvedQuality = useMemo(
    () => resolveQuality(qualityTierSel, globalThis.devicePixelRatio || 1, reducedMotion),
    [qualityTierSel, reducedMotion],
  )
  const chooseQualityTier = (tier: QualityTier) => {
    setQualityTierSel(tier)
    saveQualityTier(tier)
  }
  const chooseLunaVoice = (settings: LunaVoiceSettings) => {
    setLunaVoice(settings)
    saveLunaVoiceSettings(settings)
    if (!settings.enabled) stopLunaVoice()
  }
  const onQualityEffective = (tier: EffectiveTier) => {
    setEffectiveTier(tier)
    if (tier === 'low' && resolvedQuality.tier !== 'low') {
      setLuna('Graphics eased off a notch to keep the Lane smooth on this device.')
    }
  }

  // Audio unlocks on the first gesture (browser autoplay rules), then the
  // mood follows night + open drawer, and rain ambience follows the weather.
  useEffect(() => {
    const unlock = () => audioEngine.unlock()
    globalThis.addEventListener('pointerdown', unlock)
    globalThis.addEventListener('keydown', unlock)
    return () => {
      globalThis.removeEventListener('pointerdown', unlock)
      globalThis.removeEventListener('keydown', unlock)
    }
  }, [])

  useEffect(() => {
    audioEngine.setMood(moodForContext({ isNight: laneTime?.isNight ?? false, drawer }))
  }, [laneTime?.isNight, drawer])

  useEffect(() => {
    audioEngine.setRain(laneTime?.weather === 'rain')
  }, [laneTime?.weather])

  // Morning Outfit Weather Forecast card: once per Lane day Luna points at
  // today's wear forecast (full card lives in the Style Daybook forecast tab).
  useEffect(() => {
    if (!laneTime || screen !== 'play') return
    const day = laneTime.dayIndex
    if (morningSeenRef.current.has(day)) return
    morningSeenRef.current.add(day)
    setMorningDay(day)
    const weatherLabel = laneTime.weather === 'rain' ? 'rain' : laneTime.weather === 'cloudy' ? 'cloud' : 'clear skies'
    setLuna(`Morning on the Lane — ${weatherLabel} today, Day ${day + 1}. Your wear forecast is ready in the Style drawer; dress for the sky and I'll rate it.`)
  }, [laneTime?.dayIndex, screen]) // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = useCallback(async () => {
    const next = await loadGameState()
    setState(next)
    return next
  }, [])

  useEffect(() => {
    if (loaded.current) return
    loaded.current = true
    const hydrate = async () => {
      try {
        const [profile, outfit, game] = await Promise.all([loadAvatar(), loadOutfit(), loadGameState()])
        const props = profileToAvatar(profile)
        setAvatar(props)
        setAvatarName(profile.display_name || '')
        setSavedAvatar(Boolean(profile.saved && profile.display_name))
        setState(game)
        const worn = outfitToLook(outfit.items)
        if (worn) {
          setLook(worn)
          setDraftLook(worn)
        }
        setLuna('Welcome home. The mirror is on your left; we have a neighbour to impress.')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load your ORVYNE state.')
      } finally {
        setHydrating(false)
      }
    }
    void hydrate()
  }, [])

  const mission = state?.active_mission ?? (state ? activeMissionFor(state.missions) : null)
  const completed = mission?.status === 'completed'
  const hasLook = Boolean(look)
  const objective = objectiveFor(mission, hasLook)
  const missionLocation = locationForMission(mission)
  const distance = metersBetween(player.x, player.z, missionLocation.x, missionLocation.z)

  useEffect(() => {
    if (screen !== 'play' || !mission || mission.status !== 'available' || accepted.current) return
    accepted.current = true
    setBusy(true)
    acceptMission(mission.id)
      .then(() => refresh())
      .catch(err => setError(err instanceof Error ? err.message : 'Luna could not start the mission.'))
      .finally(() => setBusy(false))
  }, [screen, mission, refresh])

  useEffect(() => {
    if (completed) setLuna(`${mission?.title ?? 'Chapter'} complete. The Lane will remember it — the Missions drawer holds the next chapter.`)
    else if (mission?.status === 'accepted' && !hasLook) setLuna(`The mirror is on your left. Pick a look for ${mission.giver} — ${mission.dress_code.toLowerCase()}.`)
    else if (mission?.status === 'accepted' && hasLook) setLuna(`${mission.location_label} is your stage. Head there and present the look.`)
  }, [completed, mission?.status, hasLook])

  const enterPlay = () => {
    setScreen('play')
    setDrawer(null)
    setBriefing(!completed)
    setLuna('Welcome to ORVYNE Lane. Start at the mirror, then head down the street to Studio 12.')
  }

  const onSaveAvatar = async (input: { name: string; type: AvatarProps['type']; primary: string; secondary: string }) => {
    const profile = await saveAvatar({
      display_name: input.name,
      avatar_type: input.type,
      primary_color: input.primary,
      secondary_color: input.secondary,
    })
    setAvatar(profileToAvatar({ ...profile, saved: true }))
    setAvatarName(input.name)
    setSavedAvatar(true)
    setLuna(`Welcome home, ${input.name}. The mirror is on your left; Luna has a first mission for you.`)
    setScreen('arrive')
    void refresh().catch(() => undefined)
  }

  const open = (id: Exclude<DrawerId, null>) => {
    setError('')
    if (id === 'mirror') setDraftLook(look ?? STARTER_LOOKS[0])
    setDrawer(id)
  }

  const onPickLook = (picked: Look) => {
    setDraftLook(picked)
    if (drawer === 'wardrobe') setDrawer('mirror')
  }

  const toggleSound = (on: boolean) => {
    chooseAudioSettings({ ...audioSettings, sfx: { ...audioSettings.sfx, on } })
    if (on) { audioEngine.unlock(); playChime('interact', false) }
  }

  const { confirmLook, wearFromWardrobe, fashionChanged, submit, talkToNpc, acceptMissionById, tryOnPiece, wearPreview } =
    useLookFlow({
      mission, look, draftLook, previewLook, npcNear, player, laneTime, soundOn,
      setBusy, setError, setLuna, setLook, setDraftLook, setPreviewLook,
      setDrawer, setWardrobeVersion, setResult, refresh,
      onRewardFx: () => { setCoinFlyKey(k => k + 1); setEdgeGlowKey(k => k + 1) },
    })

  const bumpLines = [
    'Oof — mind the furniture.',
    "That's solid, by the way.",
    'Careful — the furniture bites back.',
    'Ouch. Walls: undefeated.',
  ]
  const bumpCount = useRef(0)
  const bumpInto = () => {
    playChime('interact', !soundOn, 0.4)
    setLuna(bumpLines[bumpCount.current++ % bumpLines.length])
  }

  const interact = (target: NearTarget) => {
    if (!target) {
      talkToNpc()
      return
    }
    if (target === 'seat') {
      playChime('interact', !soundOn, 0.6)
      setSeatToggle(v => v + 1)
      return
    }
    if (target === 'boutique') {
      playChime('interact', !soundOn, 0.6)
      if (mission?.status === 'accepted' && mission.location_id === 'lane-boutique') open('challenge')
      else open('shop')
      return
    }
    if (target === 'trial') {
      playChime('interact', !soundOn, 0.6)
      open('fitting')
      return
    }
    if (target === 'cafe') {
      playChime('interact', !soundOn, 0.6)
      if (mission?.status === 'accepted' && mission.location_id === 'lane-cafe') open('challenge')
      else open('friends')
      return
    }
    playChime('interact', !soundOn)
    if (target === 'wardrobe') open('wardrobe')
    else if (target === 'mirror') open('mirror')
    else if (target === 'studio') open('challenge')
  }

  const sidebarOpen = (id: Exclude<DrawerId, null>) => {
    if (['fitting', 'jewellery', 'home', 'friends', 'stories', 'memories', 'studio', 'luna', 'settings'].includes(id)) {
      open(id)
      return
    }
    open(id)
  }

  const avatarHex = useMemo(() => ({
    type: avatar.type,
    primary: avatar.primary,
    secondary: avatar.secondary,
    modelSpec: avatar.modelSpec,
    fullBodyImage: avatar.fullBodyImage,
    heightScale: previewScale.height,
    buildScale: previewScale.build,
  }), [avatar, previewScale])

  const drawerActive = drawer !== null
  const paused = screen !== 'play' || drawerActive

  return (
    <div className="ory-game">
      {/* Pack 2: one renderer for every screen — the world never unmounts. */}
      <WorldCanvas
            avatar={avatarHex}
            look={screen === 'avatar' ? (starterPreview ?? look) : (previewLook ?? look)}
            mode={screen === 'play' ? (result && drawer === 'challenge' ? 'reveal' : 'play') : screen}
            paused={paused}
            onNear={setNear}
            onInteract={interact}
            onPosition={(x, z, yaw) => setPlayer({ x, z, yaw })}
            onClock={setLaneTime}
            onNpcNear={setNpcNear}
            onTalkNpc={talkToNpc}
            onSeatPrompt={setSeatPrompt}
            onBump={bumpInto}
            seatToggle={seatToggle}
            quality={resolvedQuality}
            onQualityEffective={onQualityEffective}
            photoFov={photoFov}
            photoToggle={photoToggle}
            onCameraMode={setCameraMode}
            emoteRequest={emoteRequest}
            onFootstep={surface => audioEngine.playFootstep(surface)}
      />
      {screen === 'play' && (
        <>
          <SideBar state={state} active={drawer} onOpen={sidebarOpen} />
          <Hud
            objective={objective}
            luna={luna}
            near={near}
            player={player}
            distance={completed ? 0 : distance}
            completed={completed}
            onInteract={() => interact(near)}
            laneTime={laneTime}
            npcPrompt={npcNear && !near ? npcNear.name : null}
            seatPrompt={seatPrompt}
            emoteOpen={emoteOpen}
            onToggleEmotes={() => setEmoteOpen(v => !v)}
            onEmote={handleEmote}
            cameraMode={cameraMode}
            photoFov={photoFov}
            onPhotoFov={setPhotoFov}
            onExitPhoto={() => setPhotoToggle(v => v + 1)}
          />
          <CoinArc flyKey={coinFlyKey} />
          <EdgeGlow glowKey={edgeGlowKey} />
          <div className="ory-game-top">
            <span className="ory-brand">ORVYNE</span>
            <button type="button" className="ory-signout-mini" onClick={() => void logout()}>Sign out</button>
          </div>
        </>
      )}

      {hydrating && <LoadingPanel />}

      {screen === 'title' && (
        <TitleScreen
          savedName={savedAvatar ? avatarName : ''}
          onNew={() => setScreen('avatar')}
          onContinue={() => setScreen(savedAvatar ? 'arrive' : 'avatar')}
          onSettings={() => open('settings')}
        />
      )}
      {screen === 'avatar' && (
        <AvatarScreen
          initialName={avatarName}
          initialType={avatar.type}
          initialPrimary={hex(avatar.primary)}
          initialSecondary={hex(avatar.secondary)}
          initialHeight={previewScale.height}
          initialBuild={previewScale.build}
          onScaleChange={choosePreviewScale}
          onPreviewLook={setStarterPreview}
          onPreviewAvatar={patch => setAvatar(prev => ({ ...prev, ...patch }))}
          onSave={onSaveAvatar}
          onBack={() => setScreen('title')}
        />
      )}
      {screen === 'arrive' && <ArrivalScreen onEnter={enterPlay} />}

      {screen === 'play' && briefing && mission && !completed && (
        <MissionBriefing
          mission={mission}
          onOpenMission={() => { setBriefing(false); open('missions') }}
          onExplore={() => setBriefing(false)}
        />
      )}

      <Drawers
        drawer={drawer}
        state={state}
        look={drawer === 'mirror' ? draftLook : drawer === 'fitting' ? (previewLook ?? look) : look}
        busy={busy}
        error={error}
        result={result}
        onClose={() => { setDrawer(null); if (drawer === 'fitting') setPreviewLook(null) }}
        onOpen={open}
        onPickLook={onPickLook}
        onConfirmLook={() => void confirmLook()}
        onSubmit={() => void submit()}
        soundOn={soundOn}
        onToggleSound={toggleSound}
        qualityTier={qualityTierSel}
        effectiveTier={effectiveTier}
        onQualityTier={chooseQualityTier}
        audioSettings={audioSettings}
        onAudioSettings={chooseAudioSettings}
        lunaVoice={lunaVoice}
        onLunaVoice={chooseLunaVoice}
        onTestLunaVoice={() => speakLuna('Hello, traveller. Luna at your side.', { ...lunaVoiceRef.current, enabled: true })}
        onAcceptMission={acceptMissionById}
        wardrobeVersion={wardrobeVersion}
        onWearWardrobe={next => void wearFromWardrobe(next)}
        previewLook={previewLook}
        onTryPiece={tryOnPiece}
        onClearPreview={() => setPreviewLook(null)}
        onWearPreview={() => void wearPreview()}
        onFashionChanged={fashionChanged}
        laneHour={laneTime?.hour ?? 12}
        laneDayIndex={laneTime?.dayIndex ?? 0}
        laneWeather={laneTime?.weather ?? 'clear'}
        laneIsNight={laneTime?.isNight ?? false}
        styleTab={styleTab}
        onStyleTab={setStyleTab}
        onSay={setLuna}
      />

      {screen === 'play' && morningDay !== null && !drawerActive && (
        <div className="ory-morning-card" role="status">
          <p>
            <small>Luna · What to wear today</small>
            Day {morningDay + 1} · {laneTime?.weather ?? 'clear'} on the Lane
          </p>
          <button
            type="button" className="ory-btn ory-btn--primary"
            onClick={() => { setStyleTab('forecast'); setMorningDay(null); open('style') }}
          >
            Today’s forecast
          </button>
          <button type="button" className="ory-morning-close" aria-label="Dismiss forecast card" onClick={() => setMorningDay(null)}>×</button>
        </div>
      )}

      {error && screen === 'play' && !drawerActive && (
        <div className="ory-toast ory-toast--error" role="alert">{error}</div>
      )}
      {busy && screen === 'play' && !drawerActive && (
        <div className="ory-toast" role="status">Talking to the gateway…</div>
      )}
    </div>
  )
}

export default function OrvyneGame() {
  return (
    <AuthProvider>
      <Gate>
        <GameShell />
      </Gate>
    </AuthProvider>
  )
}
