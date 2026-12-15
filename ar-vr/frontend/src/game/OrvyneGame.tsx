import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthProvider, useAuth } from '../lib/auth'
import { audioEngine, loadAudioSettings, moodForContext, playChime, saveAudioSettings, sanitiseAudioSettings, venueAmbienceFor, type AudioSettings } from '../lib/audioEngine'
import type { AvatarProps } from './avatar/types'
import { WorldCanvas, type LaneTimeInfo, type NearTarget, type NpcNear, type PlaceInfo, type VenueNearInfo } from './world/WorldCanvas'
import { SideBar } from './ui/SideBar'
import { CoinArc, EdgeGlow, Hud, IntroCards, SeasonCard } from './ui/Hud'
import { seasonForDay } from './world/trend'
import { clockState } from './world/laneClock'
import { rumbleGamepad } from '../lib/haptics'
import { Drawers } from './ui/Drawers'
import { ArrivalScreen, AvatarScreen, MissionBriefing, TitleScreen } from './screens/Screens'
import { useLookFlow } from './state/useLookFlow'
import { Gate, LoadingPanel } from './screens/AuthScreens'
import { clampPreviewScale } from './world/characterLife'
import { DESTINATION_SITES } from './world/destinations'
import { createLaneWorldRuntime } from './world/worldRuntimeBridge'
import { createWorldGateway } from '../world/worldGateway'
import { loadHomeBuild, loadVisitedHomeBuild, saveHomeBuild } from './net/homeApi'
import { recordNpcWorldEvent } from '../lib/npcWorldEvents'
import { usePresence } from './state/usePresence'
import { garmentKind } from '../lib/garment'
import { captionForChime, clearResumeSave, keyBindingsOf, loadGameSettings, readResumeSave, saveGameSettings, writeResumeSave, sanitiseGameSettings, type GameSettings, type ResumeSaveInput } from './settings'
import { api as lunaApi } from '../lib/api'
import { getLunaProactive, setLunaWorldZone } from '../lib/lunaChat'
import { generateMagazine, getForecast } from './net/styleApi'
import type { LunaAppearanceState } from './ui/LunaPanel'
import { listCaptures, saveCapture } from './net/eventsApi'
import { claimGardenSecret, claimRooftopSecret, listPets, type PetRow } from './net/socialApi'
import type { HomeBuildStateData } from './state/types'
import {
  acceptMission, loadAvatar, loadGameState, loadOutfit, profileToAvatar, saveAvatar,
} from './net/gameApi'
import { saveAvatarModel, type AvatarModelSpec } from '../lib/avatarModel'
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
  const [morningForecast, setMorningForecast] = useState<{ headline: string; palette: string[] } | null>(null)
  const morningSeenRef = useRef<Set<number>>(new Set())
  // Pack 4 audio buses (music/ambience/sfx); SFX on/off replaces the old toggle.
  const [audioSettings, setAudioSettings] = useState<AudioSettings>(() => loadAudioSettings())
  const [gameSettings, setGameSettingsState] = useState<GameSettings>(() => loadGameSettings())
  const chooseGameSettings = (next: GameSettings) => {
    const clean = sanitiseGameSettings(next)
    setGameSettingsState(clean)
    saveGameSettings(clean)
  }
  const [teleportRequest, setTeleportRequest] = useState<{ x: number; z: number; yaw: number; nonce: number } | null>(null)
  const [introStep, setIntroStep] = useState(0)
  const [seasonCard, setSeasonCard] = useState<string | null>(null)
  const prevSeasonRef = useRef<string | null>(null)
  const soundOn = audioSettings.sfx.on
  const chooseAudioSettings = (next: AudioSettings) => {
    const clean = sanitiseAudioSettings(next)
    setAudioSettings(clean)
    saveAudioSettings(clean)
    audioEngine.applySettings(clean)
  }
  // Pack 4 camera + emote UI state.
  const [cameraMode, setCameraMode] = useState<'follow' | 'first' | 'photo'>('follow')
  const [homeBuild, setHomeBuild] = useState<HomeBuildStateData | null>(null)
  const [visiting, setVisiting] = useState<{ hostId: string; sessionId: string; hostName: string } | null>(null)
  // Priority 4: while visiting, the host's saved home (rooms, furniture,
  // paint, floor, lighting) replaces ours in the world; our own build is
  // untouched underneath and returns the moment the visit ends.
  const [visitingBuild, setVisitingBuild] = useState<HomeBuildStateData | null>(null)
  const preVisitPosRef = useRef<{ x: number; z: number; yaw: number } | null>(null)
  const playerPosRef = useRef({ x: 0, z: 9, yaw: 0 })
  const [pet, setPet] = useState<{ species: string; name: string; coat_color?: string; accessory?: string } | null>(null)
  const [petsCount, setPetsCount] = useState(0)
  const [capturesCount, setCapturesCount] = useState(0)
  const [driving, setDriving] = useState(false)
  const [vehicle, setVehicle] = useState<{ driving: boolean; x: number; z: number; yaw: number } | null>(null)
  const [initialResume] = useState(() => readResumeSave())
  const [photoFilter, setPhotoFilter] = useState<'none' | 'warm' | 'mono'>('none')
  const [photoSticker, setPhotoSticker] = useState('none')
  const [lunaAppearance, setLunaAppearance] = useState<LunaAppearanceState & { drone: boolean } | null>(null)
  const [photoFov, setPhotoFov] = useState(55)
  const [photoToggle, setPhotoToggle] = useState(0)
  const [emoteOpen, setEmoteOpen] = useState(false)
  const [emoteRequest, setEmoteRequest] = useState<{ emote: 'wave' | 'twirl' | 'pose' | 'dance'; nonce: number } | null>(null)
  const emoteNonceRef = useRef(0)
  // R2 E1 captions for key sounds (chimes + weather turns).
  const [caption, setCaption] = useState<{ text: string; key: number } | null>(null)
  const captionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const captionsOnRef = useRef(true)
  const showCaption = (text: string) => {
    if (!captionsOnRef.current) return
    setCaption({ text, key: Date.now() })
    if (captionTimerRef.current) clearTimeout(captionTimerRef.current)
    captionTimerRef.current = setTimeout(() => setCaption(null), 3500)
  }
  // Pack 4 reward juice triggers.
  const [coinFlyKey, setCoinFlyKey] = useState(0)
  const [edgeGlowKey, setEdgeGlowKey] = useState(0)
  const capturePhoto = async () => {
    const canvas = document.querySelector('.ory-world canvas') as HTMLCanvasElement | null
    if (!canvas) return
    try {
      // Photo Mode 2.0: filters, gold frame and sticker composited locally.
      const out = document.createElement('canvas')
      out.width = canvas.width
      out.height = canvas.height
      const ctx2d = out.getContext('2d')
      if (ctx2d) {
        ctx2d.filter = photoFilter === 'warm' ? 'sepia(0.35) saturate(1.25)' : photoFilter === 'mono' ? 'grayscale(1) contrast(1.1)' : 'none'
        ctx2d.drawImage(canvas, 0, 0)
        ctx2d.filter = 'none'
        const lw = Math.max(8, Math.round(out.width * 0.012))
        ctx2d.strokeStyle = 'rgba(216,185,138,0.95)'
        ctx2d.lineWidth = lw
        ctx2d.strokeRect(lw / 2, lw / 2, out.width - lw, out.height - lw)
        if (photoSticker !== 'none') {
          ctx2d.font = `${Math.round(out.width * 0.055)}px serif`
          ctx2d.fillText(photoSticker, out.width - lw - Math.round(out.width * 0.09), lw + Math.round(out.height * 0.07))
        }
      }
      const dataUrl = out.toDataURL('image/png')
      await saveCapture(
        dataUrl,
        `Lane ${laneTime?.label ?? ''} · Day ${(laneTime?.dayIndex ?? 0) + 1}`,
        locationIdNear(player.x, player.z).id,
        { fov: photoFov, mode: 'photo' },
      )
      setCapturesCount(count => count + 1)
      setLuna('Captured. It is in your album — the Codex counts photo moments.')
      setEdgeGlowKey(k => k + 1)
      playChime('interact', !soundOn, 0.6)
      void refresh().catch(() => undefined)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That capture could not be saved.')
    }
  }

  const navigateGuidance = (locationId: string): string => {
    // Destination ids (from Luna multi-step plans) guide to that venue's real
    // street door; mission location ids keep their original points.
    const site = DESTINATION_SITES.find(candidate => candidate.destinationId === locationId)
    const target = site
      ? { x: site.returnSpot.x, z: site.returnSpot.z, label: site.name }
      : locationForMission({ ...mission, location_id: locationId } as never)
    const metres = metersBetween(player.x, player.z, target.x, target.z)
    const bearing = Math.atan2(-(target.x - player.x), -(target.z - player.z))
    const dirs = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west']
    const dir = dirs[Math.round((((bearing % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2)) / (Math.PI / 4)) % 8]
    const line = metres < 4
      ? `We are basically there — ${target.label} is right here.`
      : `${target.label} is about ${metres} metres ${dir} of us. Follow the Lane and I will keep you company.`
    setNavigationTarget({ x: target.x, z: target.z, label: target.label })
    setLuna(line)
    return line
  }

  const presenceRef = useRef<ReturnType<typeof usePresence> | null>(null)
  const handleEmote = (emote: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit') => {
    if (emote === 'sit') setSeatToggle(v => v + 1)
    else {
      emoteNonceRef.current++
      setEmoteRequest({ emote, nonce: emoteNonceRef.current })
      presenceRef.current?.sendEmote(emote)
    }
    setEmoteOpen(false)
    playChime('interact', !soundOn, 0.5)
  }
  const [player, setPlayer] = useState<{ x: number; z: number; yaw: number; pitch: number }>({ x: 0, z: 9, yaw: 0, pitch: 0 })
  const [seated, setSeated] = useState<{ x: number; z: number; label: string } | null>(null)
  // Priority 1 persistent world: streamed destination the player is inside.
  const [place, setPlace] = useState<PlaceInfo | null>(null)
  // The headless world runtime mirrors the 3D destination session so world
  // state (active place, events, activities) has one model behind both.
  const [worldRuntime] = useState(() => createLaneWorldRuntime({ services: createWorldGateway() }))
  const [venueNear, setVenueNear] = useState<VenueNearInfo | null>(null)
  const [venueToggle, setVenueToggle] = useState(0)
  const [travelRequest, setTravelRequest] = useState<{ destinationId: string; nonce: number } | null>(null)
  const travelNonceRef = useRef(0)
  const [navigationTarget, setNavigationTarget] = useState<{ x: number; z: number; label: string } | null>(null)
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

  const resolvedQuality = useMemo(() => {
    const base = resolveQuality(qualityTierSel, globalThis.devicePixelRatio || 1, reducedMotion)
    return { ...base, pixelRatioCap: Math.min(base.pixelRatioCap, gameSettings.resolutionScale) }
  }, [qualityTierSel, reducedMotion, gameSettings.resolutionScale])
  const chooseQualityTier = (tier: QualityTier) => {
    setQualityTierSel(tier)
    saveQualityTier(tier)
  }
  const chooseLunaVoice = (settings: LunaVoiceSettings) => {
    setLunaVoice(settings)
    saveLunaVoiceSettings(settings)
    if (!settings.enabled) stopLunaVoice()
  }
  useEffect(() => {
    document.documentElement.style.fontSize = `${(16 * gameSettings.textScale) / 100}px`
    return () => { document.documentElement.style.fontSize = '' }
  }, [gameSettings.textScale])

  // Resume save: position, mission and vehicle. The snapshot lives in a ref
  // so the 8 s interval is not torn down on every step (which used to reset
  // the timer forever while walking) and so page-hide can flush the exact
  // last position. The car change also writes immediately.
  const resumeSnapshotRef = useRef<ResumeSaveInput>({
    x: player.x, z: player.z, yaw: player.yaw,
    missionId: state?.active_mission?.id ?? null,
    vehicle,
    laneSeconds: laneTime?.elapsed ?? null,
    cameraMode,
    pitch: player.pitch,
    seat: seated ? { x: seated.x, z: seated.z } : null,
    place: place
      ? { destinationId: place.destinationId, x: player.x, z: player.z, yaw: player.yaw, pitch: player.pitch, returnSpot: place.returnSpot }
      : null,
  })
  resumeSnapshotRef.current = {
    x: player.x, z: player.z, yaw: player.yaw,
    missionId: state?.active_mission?.id ?? null,
    vehicle,
    laneSeconds: laneTime?.elapsed ?? null,
    cameraMode,
    pitch: player.pitch,
    seat: seated ? { x: seated.x, z: seated.z } : null,
    place: place
      ? { destinationId: place.destinationId, x: player.x, z: player.z, yaw: player.yaw, pitch: player.pitch, returnSpot: place.returnSpot }
      : null,
  }
  useEffect(() => {
    if (screen !== 'play') return
    const flush = () => writeResumeSave(resumeSnapshotRef.current)
    const id = globalThis.setInterval(flush, 8000)
    const onVisibility = () => { if (document.visibilityState === 'hidden') flush() }
    globalThis.addEventListener('pagehide', flush)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      globalThis.clearInterval(id)
      globalThis.removeEventListener('pagehide', flush)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [screen])
  useEffect(() => {
    if (screen !== 'play' || !vehicle) return
    writeResumeSave(resumeSnapshotRef.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vehicle])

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
    // Radio on wheels: upbeat while driving; inside a streamed venue the
    // room's own ambience profile leads (R2 B2); otherwise surface mood.
    const venue = place ? venueAmbienceFor(place.category) : null
    audioEngine.setMood(driving ? 'upbeat' : venue ? venue.mood : moodForContext({ isNight: laneTime?.isNight ?? false, drawer }))
    audioEngine.setChatterRate(venue ? venue.chatterRate : 0.12)
  }, [laneTime?.isNight, drawer, driving, place?.destinationId, place?.category])

  useEffect(() => {
    // Rain is muffled indoors: streamed venues are roofed spaces.
    audioEngine.setRain(laneTime?.weather === 'rain' && !place)
  }, [laneTime?.weather, place?.destinationId])

  // R2 E1: caption listener for chimes + weather-turn captions.
  captionsOnRef.current = gameSettings.captions
  useEffect(() => {
    audioEngine.setChimeListener(kind => showCaption(captionForChime(kind)))
    return () => audioEngine.setChimeListener(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const prevWeatherRef = useRef<string | null>(null)
  useEffect(() => {
    const weather = laneTime?.weather
    if (!weather) return
    const prev = prevWeatherRef.current
    prevWeatherRef.current = weather
    if (prev === null || prev === weather) return
    if (weather === 'rain') showCaption('[rain begins — patter on the Lane]')
    else if (prev === 'rain') showCaption('[rain eases]')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [laneTime?.weather])

  useEffect(() => {
    if (!laneTime) return
    const season = seasonForDay(laneTime.dayIndex)
    const prev = prevSeasonRef.current
    prevSeasonRef.current = season
    if (prev !== null && prev !== season) {
      setSeasonCard(season)
      // R2 D4: the season-end cover auto-composes (idempotent per season;
      // failures stay silent here — the Magazine tab can always rebuild it).
      generateMagazine(false)
        .then(next => { if (!next.replayed) setLuna(`A new season, a new cover — "${next.cover.headline}". Find it in the Magazine tab.`) })
        .catch(() => undefined)
      const id = globalThis.setTimeout(() => setSeasonCard(null), 3400)
      return () => globalThis.clearTimeout(id)
    }
    return undefined
  }, [laneTime?.dayIndex])

  // Pack 8: tell the gateway Luna where we are, greet with a briefing once
  // per day, and surface proactive suggestions sparingly (never guilt).
  useEffect(() => {
    if (screen !== 'play') return
    const insideHome = player.x >= -5 && player.x <= 5 && player.z >= 2 && player.z <= 20
    setLunaWorldZone(place ? `venue:${place.destinationId}` : insideHome ? 'home' : 'orvyne-lane')
  }, [screen, player.x, player.z, place])

  // Keep the headless world runtime in step with the 3D destination session:
  // entering a venue enters it there too (and records the server session),
  // leaving returns the runtime to idle. Failures stay silent because the 3D
  // world already works offline.
  useEffect(() => {
    if (screen !== 'play') return
    const destinationId = place?.destinationId ?? null
    const active = worldRuntime.state.destinationId
    if (!destinationId) {
      if (active) void worldRuntime.exit().catch(() => undefined)
      return
    }
    if (active === destinationId) return
    void worldRuntime.enter(destinationId).catch(() => undefined)
  }, [screen, place?.destinationId, worldRuntime])

  // Delight: Luna hums after ~25s idle (polish rounds).
  const lastMoveRef = useRef({ x: player.x, z: player.z, at: Date.now() })
  useEffect(() => {
    const moved = Math.hypot(player.x - lastMoveRef.current.x, player.z - lastMoveRef.current.z)
    if (moved > 0.6) lastMoveRef.current = { x: player.x, z: player.z, at: Date.now() }
  }, [player.x, player.z])
  useEffect(() => {
    if (screen !== 'play') return
    const id = globalThis.setInterval(() => {
      if (drawer) return
      if (Date.now() - lastMoveRef.current.at > 25000 && audioEngine.hum()) {
        lastMoveRef.current.at = Date.now()
        setLuna('Luna: “♪ ∼ ♪”')
      }
    }, 5000)
    return () => globalThis.clearInterval(id)
  }, [screen, drawer])

  const briefedDayRef = useRef<number | null>(null)
  useEffect(() => {
    if (screen !== 'play' || !laneTime || briefedDayRef.current === laneTime.dayIndex) return
    briefedDayRef.current = laneTime.dayIndex
    lunaApi<Record<string, unknown>>('/api/luna/briefing')
      .then(data => {
        const text = String(data.body ?? data.text ?? data.summary ?? '')
        if (text) setLuna(`Luna: “${text}”`)
      })
      .catch(() => undefined)
  }, [screen, laneTime?.dayIndex])

  const lastProactiveRef = useRef(0)
  useEffect(() => {
    if (screen !== 'play' || drawer) return
    const id = globalThis.setInterval(() => {
      const now = Date.now()
      if (now - lastProactiveRef.current < 180000) return
      getLunaProactive()
        .then(response => {
          const first = response.suggestions?.[0]
          if (first) {
            lastProactiveRef.current = now
            setLuna(`Luna: “${first.body}”`)
          }
        })
        .catch(() => undefined)
    }, 45000)
    return () => globalThis.clearInterval(id)
  }, [screen, drawer])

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
    let active = true
    getForecast(day, laneTime.weather)
      .then(next => {
        if (!active) return
        setMorningForecast({ headline: next.headline, palette: next.palette_hint })
        if (next.headline) setLuna(`Morning on the Lane — ${next.headline}`)
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [laneTime?.dayIndex, screen]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let active = true
    loadHomeBuild()
      .then(next => { if (active) setHomeBuild(next) })
      .catch(() => undefined)
    listPets()
      .then(list => {
        if (!active) return
        setPetsCount(list.length)
        const first = list[0]
        setPet(first ? { species: first.species, name: first.name, coat_color: first.coat_color, accessory: first.accessory } : null)
      })
      .catch(() => undefined)
    listCaptures()
      .then(list => { if (active) setCapturesCount(list.length) })
      .catch(() => undefined)
    lunaApi<{ shell_color: string; eye_color: string; accent_color: string; accessory: string; theme: string }>('/api/luna/companion')
      .then(row => {
        if (!active) return
        setLunaAppearance({
          shellColor: row.shell_color, eyeColor: row.eye_color, accentColor: row.accent_color,
          accessory: (row.accessory as LunaAppearanceState['accessory']) ?? 'none',
          theme: (row.theme as LunaAppearanceState['theme']) ?? 'companion',
          drone: false,
        })
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  const refresh = useCallback(async () => {
    const next = await loadGameState()
    setState(next)
    return next
  }, [])

  const refreshAfterLunaAction = useCallback(async () => {
    try {
      const [outfit, game] = await Promise.all([loadOutfit(), loadGameState()])
      const worn = outfitToLook(outfit.items)
      if (worn) {
        setLook(worn)
        setDraftLook(worn)
        setWardrobeVersion(v => v + 1)
      }
      setState(game)
      if (!visitingBuild) {
        const build = await loadHomeBuild()
        setHomeBuild(build)
      }
    } catch {
      // The tool already reported its own honest failure; keep local state.
    }
  }, [visitingBuild])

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
    try {
      if (globalThis.localStorage?.getItem('ory-intro-seen') !== '1') setIntroStep(1)
    } catch { /* intro is best-effort */ }
    const saved = readResumeSave()
    // Inside a streamed venue the canvas has already resumed the exact spot.
    if (saved && !saved.place && Math.hypot(saved.x - 0, saved.z - 9) > 2) {
      setTeleportRequest({ x: saved.x, z: saved.z, yaw: saved.yaw, nonce: Date.now() })
    }
    setScreen('play')
    setDrawer(null)
    setBriefing(!completed)
    setLuna('Welcome to ORVYNE Lane. Start at the mirror, then head down the street to Studio 12.')
  }

  const onSaveAvatar = async (input: {
    name: string; type: AvatarProps['type']; primary: string; secondary: string
    spec: AvatarModelSpec; photoDataUrl?: string | null
  }) => {
    const profile = await saveAvatar({
      display_name: input.name,
      avatar_type: input.type,
      primary_color: input.primary,
      secondary_color: input.secondary,
      full_body_image: input.photoDataUrl ?? undefined,
    })
    // The saved body spec is the identity every surface draws: persist the
    // creator's skin/hair/body/face edits server-side (canonicalised there),
    // then draw exactly what the server stored. A spec failure keeps the
    // basic identity saved above and says so instead of failing the save.
    let canonicalSpec = input.spec
    try {
      canonicalSpec = (await saveAvatarModel(input.spec)) ?? input.spec
    } catch {
      setLuna('Your name and colours saved, but the body details could not — check settings later.')
    }
    // Spec now carries height/build, so the legacy device-local preview
    // scale must not double-apply on this device.
    choosePreviewScale(1, 1)
    setAvatar(profileToAvatar({ ...profile, model_spec: canonicalSpec, saved: true }))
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
      ngPlus: gameSettings.iconMode && (state?.unlocks ?? []).some(u => u.key === 'title:lane-icon'),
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
      setLuna('The fitting room — step onto the rug and I will walk the camera around you. Pick a garment, choose a size, watch it drape. Nothing saves until you wear or buy it.')
      open('fitting')
      return
    }
    if (target === 'cafe') {
      playChime('interact', !soundOn, 0.6)
      if (mission?.status === 'accepted' && mission.location_id === 'lane-cafe') open('challenge')
      else open('friends')
      return
    }
    if (target === 'destination') {
      // The canvas owns the portal/venue-interactive action (same renderer).
      setVenueToggle(v => v + 1)
      return
    }
    playChime('interact', !soundOn)
    if (target === 'rooftop-secret') {
      claimRooftopSecret(laneTime?.dayIndex ?? 0)
        .then(result => {
          // NPC story beat: Theo leaves his lookout cache up here.
          setLuna(result.replayed
            ? 'Theo\'s rooftop shawl is already yours — he waves from the planters below.'
            : 'Theo\'s rooftop cache! He climbs up here to sketch the Lane — the rooftop shawl is yours.')
          setEdgeGlowKey(k => k + 1)
          void refresh().catch(() => undefined)
        })
        .catch(err => setError(err instanceof Error ? err.message : 'The rooftop chest would not open just now.'))
      return
    }
    if (target === 'secret') {
      claimGardenSecret(laneTime?.dayIndex ?? 0)
        .then(result => {
          setLuna(result.replayed
            ? 'The garden chest is already yours — the scarf is in your unlocks.'
            : 'You found the garden chest! Garden scarf unlocked — some secrets are worth the detour.')
          setEdgeGlowKey(k => k + 1)
          void refresh().catch(() => undefined)
        })
        .catch(err => setError(err instanceof Error ? err.message : 'The chest would not open just now.'))
      return
    }
    if (target === 'wardrobe') open('wardrobe')
    else if (target === 'mirror') open('mirror')
    else if (target === 'studio') open('challenge')
  }

  // Venue interactives: service doors open their drawers over the still-live
  // world (avatar/outfit untouched); the rest narrate through Luna.
  const handleVenueInteract = (info: VenueNearInfo) => {
    playChime('interact', !soundOn, 0.6)
    if (info.service === 'wya') { open('wardrobe'); return }
    if (info.service === 'tryon') { open('fitting'); return }
    if (info.service === 'velaris') { open('jewellery'); return }
    if (info.service === 'luna') { open('luna'); return }
    if (info.kind === 'info_display') setLuna(`${info.label} — stopped for a look.`)
    else if (info.kind === 'streetlight') setLuna(`${info.label} toggled.`)
    else if (info.kind === 'environmental_control') setLuna(`${info.label} cycled — feel the room change.`)
    else if (info.kind === 'door') setLuna(`${info.label} — done.`)
    else if (info.kind === 'bench' || info.kind === 'furniture') setLuna(`${info.label} — comfy.`)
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
    // Priority 2: a saved spec carries height/build; the device-local preview
    // scale only applies to legacy spec-less bodies (never double-applied).
    heightScale: avatar.modelSpec ? 1 : previewScale.height,
    buildScale: avatar.modelSpec ? 1 : previewScale.build,
  }), [avatar, previewScale])

  // Priority 4: live presence — `city` scope on the Lane, `home:<host>`
  // while visiting (server re-validates admission on every message and
  // closes revoked sockets, which ends the visit cleanly below).
  const presence = usePresence({
    scope: screen === 'play'
      ? (visiting ? `home:${visiting.hostId}` : place ? `venue:${place.destinationId}` : 'city')
      : null,
    displayName: avatarName || 'Neighbour',
    avatar: {
      type: avatar.type === 'dog' ? 'dog' : avatar.type,
      primary: avatar.primary,
      secondary: avatar.secondary,
      // Priority 2: remote rigs draw the same saved body (proportions, face,
      // hair and palette), not a generic stand-in. The photo is never sent.
      modelSpec: avatar.modelSpec ?? null,
      outfit: (look?.items ?? []).map(item => ({
        kind: garmentKind(item.category),
        slot: item.slot,
        color: item.color,
        name: item.name,
        fabric: item.fabric,
        easeMetres: item.ease,
        image_url: item.image_url,
        asset_url: item.asset_url,
      })),
    },
    positionRef: playerPosRef,
    onRevoked: () => {
      setVisiting(prev => {
        if (!prev) return prev
        setVisitingBuild(null)
        setLuna(`Your visit to ${prev.hostName}'s home ended — the host closed it, or the session expired. You're back at your own door.`)
        return null
      })
    },
  })
  presenceRef.current = presence

  const drawerActive = drawer !== null
  const paused = screen !== 'play' || drawerActive
  // Tell the player exactly where Continue will drop them (read fresh each
  // time the title shows, so it reflects the latest save).
  const titleResumeHint = useMemo(() => {
    if (screen !== 'title') return ''
    const saved = readResumeSave()
    if (!saved) return ''
    const clock = clockState(saved.laneSeconds ?? 0)
    const place = locationIdNear(saved.x, saved.z)
    return `Resumes Day ${clock.dayIndex + 1} · ${clock.label} · ${place.label}${saved.vehicle?.driving ? ' · driving' : ''}`
  }, [screen])

  return (
    <div className={[
      'ory-game',
      gameSettings.subtitles ? '' : 'ory-game--no-subtitles',
      gameSettings.dyslexiaFont ? 'ory-game--dyslexia' : '',
      gameSettings.oneHanded ? 'ory-game--one-handed' : '',
      gameSettings.highContrast ? 'ory-game--highcontrast' : '',
    ].filter(Boolean).join(' ')}>
      <svg width="0" height="0" aria-hidden style={{ position: 'absolute' }}>
        <defs>
          <filter id="ory-cb-protan"><feColorMatrix type="matrix" values="0.567 0.433 0 0 0  0.558 0.442 0 0 0  0 0.242 0.758 0 0  0 0 0 1 0" /></filter>
          <filter id="ory-cb-deutan"><feColorMatrix type="matrix" values="0.625 0.375 0 0 0  0.7 0.3 0 0 0  0 0.3 0.7 0 0  0 0 0 1 0" /></filter>
          <filter id="ory-cb-tritan"><feColorMatrix type="matrix" values="0.95 0.05 0 0 0  0 0.433 0.567 0 0  0 0.475 0.525 0 0  0 0 0 1 0" /></filter>
        </defs>
      </svg>
      {/* Pack 2: one renderer for every screen — the world never unmounts. */}
      <WorldCanvas
            avatar={avatarHex}
            look={screen === 'avatar' ? (starterPreview ?? look) : (previewLook ?? look)}
            mode={screen === 'play' ? (drawer === 'fitting' ? 'fitting' : result && drawer === 'challenge' ? 'reveal' : 'play') : screen}
            paused={paused}
            onNear={setNear}
            onInteract={interact}
            onPosition={(x, z, yaw, pitch = 0) => { playerPosRef.current = { x, z, yaw }; setPlayer({ x, z, yaw, pitch }) }}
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
            lunaAppearance={lunaAppearance ?? undefined}
            pet={pet}
            waypoint={navigationTarget ?? missionLocation}
            baseFov={gameSettings.baseFov}
            lookSensitivity={gameSettings.sensitivity}
            interactKey={gameSettings.interactKey}
            keyBindings={keyBindingsOf(gameSettings)}
            southpaw={gameSettings.southpaw}
            teleportRequest={teleportRequest}
            resumeVehicle={initialResume?.vehicle ?? null}
            resumeClockSeconds={initialResume?.laneSeconds ?? null}
            resumeCameraMode={initialResume?.cameraMode ?? null}
            resumePitch={initialResume?.pitch ?? null}
            resumeSeat={initialResume?.seat ?? null}
            resumePlace={initialResume?.place ?? null}
            travelRequest={travelRequest}
            venueToggle={venueToggle}
            onPlace={info => {
              setPlace(info)
              if (info) {
                recordNpcWorldEvent({
                  kind: 'venue_visit',
                  label: `visited ${info.name}`,
                  day: laneTime?.dayIndex ?? null,
                  location: info.name,
                })
                playChime('interact', !soundOn, 0.5)
                setLuna(`Welcome to ${info.name}. Luna is right beside you — the door behind you leads back to the street.`)
              }
            }}
            onNotice={message => setLuna(message)}
            onVenueNear={setVenueNear}
            onVenueInteract={handleVenueInteract}
            onSeatChange={setSeated}
            onVehicleChange={setVehicle}
            colourBlind={gameSettings.colourBlind}
            remotePlayers={presence.players}
            remoteEmotes={presence.remoteEmotes}
            remoteObjects={presence.remoteObjects}
            onVenueObjectChange={(objectKey, kind, state) => presence.sendObjectState(objectKey, kind, state)}
            onDrivingChange={next => {
              setDriving(next)
              if (next) {
                try { globalThis.localStorage?.setItem('ory-drove', '1') } catch { /* session only */ }
              }
            }}
            furniture={(visitingBuild ?? homeBuild)?.furniture ?? []}
            wallPaint={(visitingBuild ?? homeBuild)?.wallColors}
            floorStyle={(visitingBuild ?? homeBuild)?.floorStyle}
            lightingPreset={(visitingBuild ?? homeBuild)?.lighting}
            photoStudio={Object.values((visitingBuild ?? homeBuild)?.roomFunctions ?? {}).includes('studio')
              || ((visitingBuild ?? homeBuild)?.rooms ?? []).some(room => room.function === 'studio')}
      />
      {screen === 'play' && (
        <>
          <SideBar state={state} active={drawer} onOpen={sidebarOpen} />
          <Hud
            objective={objective}
            luna={luna}
            near={near}
            player={player}
            distance={completed || place ? 0 : distance}
            completed={completed}
            nearLabel={venueNear ? venueNear.label : null}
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
            onCapture={() => void capturePhoto()}
            photoFilter={photoFilter}
            onPhotoFilter={setPhotoFilter}
            photoSticker={photoSticker}
            onPhotoSticker={setPhotoSticker}
          />
          <CoinArc flyKey={coinFlyKey} />
          {caption && gameSettings.captions && (
            <div key={caption.key} className="ory-caption" role="status" aria-live="polite">{caption.text}</div>
          )}
          <IntroCards
            step={introStep}
            onNext={() => setIntroStep(step => step + 1)}
            onDone={() => {
              setIntroStep(0)
              try { globalThis.localStorage?.setItem('ory-intro-seen', '1') } catch { /* session only */ }
            }}
          />
          {seasonCard && <SeasonCard season={seasonCard} />}
          <EdgeGlow glowKey={edgeGlowKey} />
          <div className="ory-game-top">
            <span className="ory-brand">ORVYNE</span>
            <button type="button" className="ory-signout-mini" onClick={() => { clearResumeSave(); void logout() }}>Sign out</button>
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
          resumeHint={titleResumeHint}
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
          initialSpec={avatar.modelSpec ?? null}
          onScaleChange={choosePreviewScale}
          onPreviewLook={setStarterPreview}
          onPreviewAvatar={patch => setAvatar(prev => ({ ...prev, ...patch }))}
          onSave={onSaveAvatar}
          onBack={() => setScreen('title')}
        />
      )}
      {screen === 'arrive' && <ArrivalScreen onEnter={enterPlay} />}

      {screen === 'play' && briefing && introStep === 0 && mission && !completed && (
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
        gameSettings={gameSettings}
        onGameSettings={chooseGameSettings}
        onAudioSettings={chooseAudioSettings}
        lunaVoice={lunaVoice}
        onLunaVoice={chooseLunaVoice}
        onTestLunaVoice={() => speakLuna('Hello, traveller. Luna at your side.', { ...lunaVoiceRef.current, enabled: true })}
        onAcceptMission={acceptMissionById}
        wardrobeVersion={wardrobeVersion}
        onWearWardrobe={next => void wearFromWardrobe(next)}
        previewLook={previewLook}
        avatarBuild={previewScale.build}
        onTryPiece={tryOnPiece}
        onClearPreview={() => setPreviewLook(null)}
        onWearPreview={() => void wearPreview()}
        onFashionChanged={fashionChanged}
        laneHour={laneTime?.hour ?? 12}
        laneDayIndex={laneTime?.dayIndex ?? 0}
        playerPos={{ x: player.x, z: player.z }}
        petsCount={petsCount}
        capturesCount={capturesCount}
        onPetChanged={next => {
          const row = next as PetRow | null
          setPet(row ? { species: row.species, name: row.name, coat_color: row.coat_color, accessory: row.accessory } : null)
          void listPets().then(list => setPetsCount(list.length)).catch(() => undefined)
        }}
        laneWeather={laneTime?.weather ?? 'clear'}
        laneIsNight={laneTime?.isNight ?? false}
        styleTab={styleTab}
        onStyleTab={setStyleTab}
        onSay={setLuna}
        onEmote={emote => handleEmote(emote)}
        onOpenPhoto={() => { setDrawer(null); setPhotoToggle(v => v + 1) }}
        homeBuild={visitingBuild ?? homeBuild}
        onHomeChanged={next => {
          if (visitingBuild) return
          setHomeBuild(next)
          recordNpcWorldEvent({
            kind: 'home',
            label: 'rearranged the furniture at home',
            day: laneTime?.dayIndex ?? null,
            location: 'home',
          })
        }}
        homeReadOnly={Boolean(visitingBuild)}
        homeHostName={visiting?.hostName}
        iconModeUnlocked={(state?.unlocks ?? []).some(u => u.key === 'title:lane-icon')}
        onTravel={place => {
          setTeleportRequest({ x: place.x, z: place.z, yaw: 0, nonce: Date.now() })
          setLuna(`Travelling to ${place.label} — fast feet today.`)
          playChime('interact', !soundOn, 0.5)
        }}
        visitingSessionId={visiting?.sessionId ?? null}
        onEndVisit={() => {
          const back = preVisitPosRef.current
          setVisiting(null)
          setVisitingBuild(null)
          if (back) setTeleportRequest({ x: back.x, z: back.z, yaw: back.yaw, nonce: Date.now() })
          setLuna('Back at your own front door — your home kept exactly as you left it.')
        }}
        onVisitHome={async (hostId, sessionId, hostName) => {
          // Priority 4: load the host's saved home first. Only when it
          // arrives do we swap the world to their furniture, paint, floor
          // and lighting; a failure (revoked/expired) is reported honestly
          // instead of dressing our own home up as theirs.
          try {
            const hostBuild = await loadVisitedHomeBuild(hostId)
            preVisitPosRef.current = { ...playerPosRef.current }
            setVisiting({ hostId, sessionId, hostName })
            setVisitingBuild(hostBuild)
            setDrawer(null)
            setTeleportRequest({ x: 0, z: 6.5, yaw: 0, nonce: Date.now() })
            const pieces = hostBuild.furniture?.length ?? 0
            setLuna(`Welcome to ${hostName}'s home — ${pieces} piece${pieces === 1 ? '' : 's'} of furniture, ${hostBuild.floorStyle} floors, ${hostBuild.lighting} light, exactly as they saved it. Read-only while you visit; end it from Friends.`)
            setEdgeGlowKey(k => k + 1)
          } catch (err) {
            setError(err instanceof Error ? `That visit could not be loaded: ${err.message} Your own home is unchanged.` : 'That visit could not be loaded — your own home is unchanged.')
          }
        }}
        onImportCreationToHome={async (items, title) => {
          // Priority 6: marketplace ownership lands in the actual home.
          // Always merges into our own build (never a visited host's).
          if (visitingBuild) throw new Error('End your visit first — imports land in your own home.')
          const current = await loadHomeBuild()
          const known = new Set(current.furniture.map(item => item.id))
          const fresh = items.filter(item => !known.has(item.id))
          const merged = [...current.furniture, ...fresh].slice(0, 60)
          const saved = await saveHomeBuild({ furniture: merged })
          setHomeBuild(saved)
          recordNpcWorldEvent({
            kind: 'home',
            label: `placed ${fresh.length} piece${fresh.length === 1 ? '' : 's'} from “${title}”`,
            day: laneTime?.dayIndex ?? null,
            location: 'home',
          })
          setLuna(`Placed ${fresh.length} piece${fresh.length === 1 ? '' : 's'} from “${title}” in your home. Interior Designer counts every one.`)
          return fresh.length
        }}
        homeImportDisabled={Boolean(visitingBuild)}
        onLunaWorldChanged={refreshAfterLunaAction}
        onLunaAppearance={appearance => setLunaAppearance(appearance)}
        onNavigate={navigateGuidance}
        placeId={place?.destinationId ?? null}
        onDestinationTravel={destinationId => {
          travelNonceRef.current++
          setTravelRequest({ destinationId, nonce: travelNonceRef.current })
          playChime('interact', !soundOn, 0.5)
        }}
        onDestinationGuide={destinationId => {
          const site = DESTINATION_SITES.find(candidate => candidate.destinationId === destinationId)
          if (!site) return
          setNavigationTarget({ x: site.returnSpot.x, z: site.returnSpot.z, label: site.name })
          setLuna(`The door to ${site.name} is on the street — follow the gold beacon, then walk in.`)
        }}
        presence={{
          connected: presence.connected,
          players: presence.players,
          messages: presence.messages,
          activity: presence.activity,
          note: presence.note,
          onChat: text => presence.sendChat(text),
          onEmote: wire => handleEmote(
            wire === 'dance' ? 'dance' : wire === 'bow' || wire === 'clap' ? 'pose' : wire === 'laugh' ? 'twirl' : 'wave',
          ),
          onStartActivity: kind => presence.startActivity(kind),
          onJoinActivity: id => presence.joinActivity(id),
          onActivityAction: (action, id) => {
            if (action === 'finish') presence.finishActivity(id)
            else presence.leaveActivity(id)
          },
        }}
      />

      {screen === 'play' && morningDay !== null && !drawerActive && introStep === 0 && !briefing && (
        <div className="ory-morning-card" role="status">
          <div className="ory-morning-copy">
            <p>
              <small>Luna · What to wear today</small>
              Day {morningDay + 1} · {laneTime?.weather ?? 'clear'} on the Lane
            </p>
            {morningForecast?.headline && <p className="ory-morning-headline">{morningForecast.headline}</p>}
            {morningForecast?.palette && morningForecast.palette.length > 0 && (
              <span className="ory-style-swatches" aria-label="Today's palette hint">
                {morningForecast.palette.map(color => (
                  <i key={color} style={{ background: color, width: 18, height: 18 }} title={color} />
                ))}
              </span>
            )}
          </div>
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
