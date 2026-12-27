/**
 * OrvyneGame — orchestration only.
 *
 * All feature state lives in the GameRuntime (central typed store +
 * gateway + headless world runtime): player/avatar/outfit/destination/
 * missions/progression/wallet/inventory/home slices are read here via
 * `useGameState()` and mutated via typed dispatch / runtime methods.
 * This file wires the shell (screens, HUD, drawers, presence transport)
 * and the WorldCanvas port — it owns no feature state of its own.
 */
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthProvider, useAuth } from '../lib/auth'
import { audioEngine, playChime } from '../lib/audioEngine'
import { garmentKind } from '../lib/garment'
const WorldCanvas = lazy(() => import('./world/WorldCanvas').then(m => ({ default: m.WorldCanvas })))
import { SideBar } from './ui/SideBar'
import { CoinArc, EdgeGlow, Hud, IntroCards, SeasonCard } from './ui/Hud'
import { clockState } from './world/laneClock'
import { resolveQuality } from './world/quality'
import { Drawers } from './ui/Drawers'
import { ArrivalScreen, AvatarScreen, MissionBriefing, TitleScreen } from './screens/Screens'
import { Gate, LoadingPanel } from './screens/AuthScreens'
import { usePresence } from './state/usePresence'
import { useMultiplayerSession } from './state/useMultiplayerSession'
import {
  clearLocalGameData, clearResumeSave, keyBindingsOf, readResumeSave, writeResumeSave,
} from './settings'
import { api } from '../lib/api'
import { deleteAvatarEverything } from '../lib/avatarModel'
import { accountExportFilename, accountExportJson } from './accountExport'
import { speakLuna } from './luna/lunaVoice'
import type { PetRow } from './net/socialApi'
import type { Look } from './state/types'
import type { AvatarProps } from './avatar/types'
import { atMissionSpot, isTimedMission, locationForMission, locationIdNear, loadMissionTimer, metersBetween, missionSecondsLeft, objectiveFor, saveMissionTimer } from './state/mission'
import { GameRuntimeProvider, useGameRuntime, useGameState } from './runtime/useGameRuntime'
import { useCrafting } from './runtime/useCrafting'
import { useEchoes } from './runtime/useEchoes'
import { useShellEffects } from './runtime/useShellEffects'
import { selectActiveHomeBuild, selectActiveMission, selectSoundOn } from './runtime/gameState'
import { recordNpcWorldEvent } from '../lib/npcWorldEvents'
import { setLunaWorldActivity } from '../lib/lunaChat'
import { EchoPanel } from './ui/EchoPanel'
import { EchoSampler, type EchoAnchor, type EchoInspect, type EchoView } from './world/echoes'
import { CraftingPanel } from './ui/CraftingPanel'
import { StationWorkspace } from './ui/StationWorkspace'
import PauseMenu from './ui/PauseMenu'
import { DailyGoalsCard, useLocalGoals } from './ui/DailyGoals'
import { WorldSimulationPanel } from './ui/WorldSimulationPanel'
import { MultiplayerStatusPanel } from './ui/MultiplayerStatusPanel'
import { MultiplayerInstancesPanel } from './ui/MultiplayerInstancesPanel'
import { MultiplayerReconnectPanel } from './ui/MultiplayerReconnectPanel'
import { ActivityPanel } from './ui/ActivityPanel'
import * as craftingApi from './net/craftingApi'
import {
  buildResourceNodePayloads, emptyCraftingState, RESOURCE_DEFINITIONS, resourceLabel, type CraftingState,
} from '../lib/crafting'
import { planToWorld } from './world/props'
import { allDestinationActivities } from '../lib/destinationActivities'
import type { NearTarget, StationNearInfo } from './world/worldTypes'
import type { StationKind } from '../lib/furniture'

const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
const BUMP_LINES = [
  'Oof — mind the furniture.',
  "That's solid, by the way.",
  'Careful — the furniture bites back.',
  'Ouch. Walls: undefeated.',
]

function GameShell() {
  const { logout, user, isGuest } = useAuth()
  const runtime = useGameRuntime()
  const state = useGameState()
  useShellEffects()

  const { player, avatar, outfit, destination, interaction, home, companion, settings, ui, clock } = state
  const server = state.progression.server
  const screen = ui.screen
  const drawer = ui.drawer
  const mission = selectActiveMission(state)
  const completed = mission?.status === 'completed'
  const objective = objectiveFor(mission, Boolean(outfit.look))
  const missionLocation = locationForMission(mission)
  const distance = metersBetween(player.x, player.z, missionLocation.x, missionLocation.z)
  const canPresentNow = Boolean(mission && mission.status === 'accepted' && outfit.look && atMissionSpot(player.x, player.z, mission))

  useEffect(() => {
    if (!mission || mission.status !== 'accepted' || !isTimedMission(mission)) { setMissionSecondsLeftValue(null); return }
    const limit = mission.time_limit_seconds ?? 180
    let timer = loadMissionTimer(mission.id)
    if (!timer) {
      timer = { missionId: mission.id, startedAtMs: Date.now(), limitSeconds: limit }
      saveMissionTimer(timer)
    }
    const tick = () => setMissionSecondsLeftValue(missionSecondsLeft(timer, Date.now()))
    tick()
    const id = globalThis.setInterval(tick, 1000)
    return () => globalThis.clearInterval(id)
  }, [mission?.id, mission?.status, mission?.time_limit_seconds])

  useEffect(() => {
    if (mission?.status === 'completed') { saveMissionTimer(null); setMissionSecondsLeftValue(null) }
  }, [mission?.status])
  const soundOn = selectSoundOn(state)
  const gameSettings = settings.game
  const activeHome = selectActiveHomeBuild(state)
  const place = destination.place
  const visiting = home.visiting

  const playerPosRef = useRef({ x: 0, z: 9, yaw: 0 })
  const preVisitPosRef = useRef<{ x: number; z: number; yaw: number } | null>(null)
  const bumpCount = useRef(0)
  const initialResume = runtime.initialResume


  // Pause menu + local daily goals (offline progression loop; see localGoals.ts).
  const [pauseOpen, setPauseOpen] = useState(false)
  const [emoteNonce, setEmoteNonce] = useState(0)
  const [talkNonce, setTalkNonce] = useState(0)
  const [missionSecondsLeftValue, setMissionSecondsLeftValue] = useState<number | null>(null)
  const [revealMode, setRevealMode] = useState(false)
  const goalInputs = useMemo(() => ({
    x: player.x,
    z: player.z,
    driving: player.driving,
    lookId: outfit.look?.id ?? null,
    captures: companion.capturesCount,
    missionsDone: (server?.missions ?? []).filter(m => m.status === 'completed').length,
    insideHome: player.x >= -5 && player.x <= 5 && player.z >= 2 && player.z <= 20,
    emoteNonce,
    talkNonce,
  }), [player.x, player.z, player.driving, outfit.look?.id, companion.capturesCount, server, emoteNonce, talkNonce])
  const localGoals = useLocalGoals(goalInputs)
  useEffect(() => {
    if (screen !== 'play' || drawer !== null || pauseOpen) return
    const onKey = (event: KeyboardEvent) => {
      if (event.code === 'Escape') setPauseOpen(true)
      // Not P: that is photo mode. Enter on a focused button just clicks it.
      if (event.key === 'Enter' && !(event.target instanceof HTMLButtonElement) && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const s = runtime.getState()
        const m = selectActiveMission(s)
        if (m && m.status === 'accepted' && s.outfit.look && atMissionSpot(s.player.x, s.player.z, m)) {
          runtime.openDrawer('challenge')
        }
      }
    }
    globalThis.addEventListener('keydown', onKey)
    return () => globalThis.removeEventListener('keydown', onKey)
  }, [screen, drawer, pauseOpen, runtime])

  // Escape closes whatever panel is open (the pause menu handles the rest).
  useEffect(() => {
    if (screen !== 'play' || drawer === null || pauseOpen) return
    const onKey = (event: KeyboardEvent) => {
      if (event.code !== 'Escape') return
      runtime.dispatch({ type: 'drawer.closed' })
      if (drawer === 'fitting') runtime.dispatch({ type: 'outfit.previewChanged', look: null })
    }
    globalThis.addEventListener('keydown', onKey)
    return () => globalThis.removeEventListener('keydown', onKey)
  }, [screen, drawer, pauseOpen, runtime])

  // Guest avatar: with no gateway session the server save would throw, so a
  // guest's self is kept on this device and restored on the next visit.
  const guestRestoredRef = useRef(false)
  useEffect(() => {
    if (!isGuest || guestRestoredRef.current) return
    guestRestoredRef.current = true
    try {
      const raw = globalThis.localStorage?.getItem('ory-guest-avatar')
      if (!raw) return
      const saved = JSON.parse(raw) as { name: string; type: AvatarProps['type']; primary: number; secondary: number; spec?: AvatarProps['modelSpec'] }
      runtime.dispatch({ type: 'avatar.saved', name: saved.name, avatar: { type: saved.type, primary: saved.primary, secondary: saved.secondary, modelSpec: saved.spec ?? null } })
    } catch { /* corrupted local save: fall back to creating a fresh self */ }
  }, [isGuest, runtime])

  const saveGuestAvatar = useCallback(async (input: {
    name: string; type: AvatarProps['type']; primary: string; secondary: string
    spec: AvatarProps['modelSpec']; photoDataUrl?: string | null
  }) => {
    const primary = Number.parseInt(input.primary.replace('#', ''), 16) || 0
    const secondary = Number.parseInt(input.secondary.replace('#', ''), 16) || 0
    try {
      globalThis.localStorage?.setItem('ory-guest-avatar', JSON.stringify({
        name: input.name, type: input.type, primary, secondary, spec: input.spec ?? null,
      }))
    } catch { /* session-only guest */ }
    runtime.dispatch({
      type: 'avatar.saved', name: input.name,
      avatar: { type: input.type, primary, secondary, modelSpec: input.spec ?? null },
    })
    const starter = runtime.getState().avatar.starterPreview
    if (starter) runtime.dispatch({ type: 'outfit.worn', look: starter })
    runtime.dispatch({ type: 'luna.spoke', text: `Welcome home, ${input.name}. The mirror is on your left; Luna has a first mission for you — and your daily goals are in the corner.` })
    runtime.dispatch({ type: 'screen.changed', screen: 'arrive' })
  }, [runtime])

  // Crafting shell: state, prompts and station dialog live in the hook.
  const {
    craftingState, craftingMessage, stationNear, setStationNear,
    craftingStationOpen, setCraftingStationOpen, handleWorldInteract,
    startCraftJob, cancelCraftJob, completeCraftJob,
  } = useCrafting({ runtime, screen, activeHome, visiting, playerPosRef })

  const placeInventoryItem = useCallback((kind: string, label: string) => {
    void runtime.importCreationToHome(
      [{ id: `${kind}-${Date.now()}`, kind, room_id: 'living', x: 5, z: 4, rotation: 0, color: '#8f6448' }],
      label,
    ).catch(err => runtime.dispatch({
      type: 'ui.errorRaised',
      message: `Could not place ${label} in your home: ${err instanceof Error ? err.message : 'unknown error'}`,
    }))
  }, [runtime])

  const {
    echoViews, echoNear, setEchoNear, echoInspect, setEchoInspect,
    echoEnabled, setEchoEnabled, echoHomeEnabled, setEchoHomeEnabled,
    echoReducedMotion, setEchoReducedMotion, echoPrivacyOpen, setEchoPrivacyOpen,
    notePlayerAt, inspectEcho, tryEchoLook, saveEcho, reportEcho, forgetEchoes,
  } = useEchoes(runtime)


  const resolvedQuality = useMemo(() => {
    const base = resolveQuality(settings.qualityTier, globalThis.devicePixelRatio || 1, settings.reducedMotion)
    return { ...base, pixelRatioCap: Math.min(base.pixelRatioCap, gameSettings.resolutionScale) }
  }, [settings.qualityTier, settings.reducedMotion, gameSettings.resolutionScale])

  const avatarHex = useMemo(() => ({
    type: avatar.props.type,
    primary: avatar.props.primary,
    secondary: avatar.props.secondary,
    modelSpec: avatar.props.modelSpec,
    fullBodyImage: avatar.props.fullBodyImage,
    // A saved spec carries height/build; the device-local preview scale only
    // applies to legacy spec-less bodies (never double-applied).
    heightScale: avatar.props.modelSpec ? 1 : avatar.previewScale.height,
    buildScale: avatar.props.modelSpec ? 1 : avatar.previewScale.build,
  }), [avatar.props, avatar.previewScale])

  const presence = usePresence({
    scope: screen === 'play'
      ? (visiting ? `home:${visiting.hostId}` : place ? `venue:${place.destinationId}` : 'city')
      : null,
    displayName: avatar.name || 'Neighbour',
    companion: companion.lunaAppearance,
    vehicle: player.vehicle,
    avatar: {
      type: avatar.props.type === 'dog' ? 'dog' : avatar.props.type,
      primary: avatar.props.primary,
      secondary: avatar.props.secondary,
      modelSpec: avatar.props.modelSpec ?? null,
      outfit: (outfit.look?.items ?? []).map(item => ({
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
      const current = runtime.getState().home.visiting
      if (!current) return
      runtime.dispatch({ type: 'visit.ended' })
      runtime.dispatch({
        type: 'luna.spoke',
        text: `Your visit to ${current.hostName}'s home ended — the host closed it, or the session expired. You're back at your own door.`,
      })
    },
  })

  const multiplayer = useMultiplayerSession({
    destinationId: screen === 'play' && !visiting ? (place?.destinationId ?? 'orvyne-lane') : null,
    positionRef: playerPosRef,
    onResync: position => runtime.teleport(position.x, position.z, position.yaw ?? 0),
  })

  const handleEmote = (emote: 'wave' | 'twirl' | 'pose' | 'dance' | 'sit') => {
    setEmoteNonce(nonce => nonce + 1)
    runtime.handleEmote(emote)
    if (emote !== 'sit') presence.sendEmote(emote)
  }

  const handleDownloadData = useCallback(async () => {
    const payload = await api('/api/auth/account/export')
    const blob = new Blob([accountExportJson(payload)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = accountExportFilename()
      document.body.appendChild(link)
      link.click()
      link.remove()
    } finally {
      URL.revokeObjectURL(url)
    }
  }, [])

  const handleDeleteAvatar = useCallback(async () => {
    await deleteAvatarEverything()
    await runtime.hydrate()
  }, [runtime])

  const handleDeleteAccount = useCallback(async () => {
    await api('/api/auth/account', {
      method: 'DELETE',
      body: JSON.stringify({ confirm: 'DELETE' }),
    })
    clearLocalGameData()
    clearResumeSave()
    await logout()
  }, [logout])

  const handleChangePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    await api('/api/auth/password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    })
  }, [])

  const handleListSessions = useCallback(async () => {
    const data = await api<{ sessions: import('./screens/Screens').AccountSession[] }>('/api/auth/sessions')
    return data.sessions ?? []
  }, [])

  const handleRevokeSession = useCallback(async (sessionId: string) => {
    await api('/api/auth/sessions/revoke', {
      method: 'POST',
      body: JSON.stringify({ session_id: sessionId }),
    })
  }, [])

  const handleClearGuestSave = useCallback(() => {
    try { globalThis.localStorage?.removeItem('ory-guest-avatar') } catch { /* storage unavailable */ }
    clearResumeSave()
    void logout()
  }, [logout])

  const bumpInto = () => {
    playChime('interact', !soundOn, 0.4)
    runtime.dispatch({ type: 'luna.spoke', text: BUMP_LINES[bumpCount.current++ % BUMP_LINES.length] })
  }

  const enterPlay = () => {
    try {
      if (globalThis.localStorage?.getItem('ory-intro-seen') !== '1') {
        runtime.dispatch({ type: 'ui.introChanged', step: 1 })
      }
    } catch { /* intro is best-effort */ }
    const saved = readResumeSave()
    if (saved && !saved.place && Math.hypot(saved.x - 0, saved.z - 9) > 2) {
      runtime.teleport(saved.x, saved.z, saved.yaw)
    }
    runtime.dispatch({ type: 'screen.changed', screen: 'play' })
    runtime.dispatch({ type: 'drawer.closed' })
    runtime.dispatch({ type: 'ui.briefingChanged', briefing: !completed })
    runtime.dispatch({ type: 'luna.spoke', text: 'Welcome to ORVYNE Lane. Start at the mirror, then head down the street to Studio 12.' })
  }

  const onQualityEffective = (tier: import('./world/quality').EffectiveTier) => {
    runtime.dispatch({ type: 'settings.effectiveTierChanged', tier })
    if (tier === 'low' && resolvedQuality.tier !== 'low') {
      runtime.dispatch({ type: 'luna.spoke', text: 'Graphics eased off a notch to keep the Lane smooth on this device.' })
    }
  }

  // Luna shares the player's live activity: a presence activity when one is
  // running, otherwise the current venue, home or Lane.
  useEffect(() => {
    if (screen !== 'play') {
      setLunaWorldActivity(null)
      return
    }
    const insideHome = player.x >= -5 && player.x <= 5 && player.z >= 2 && player.z <= 20
    const shared = presence.activity
    if (shared && shared.state === 'active') {
      setLunaWorldActivity(`${shared.kind.replace(/_/g, ' ')} at ${place?.name ?? 'the Lane'}`)
    } else {
      setLunaWorldActivity(place ? `visiting ${place.name}` : insideHome ? 'at home' : 'walking the Lane')
    }
  }, [screen, player.x, player.z, place, presence.activity])

  const activeActivity = useMemo(() => {
    const active = Object.values(state.activities).filter(entry => entry.status === 'active')
    const activityState = active[active.length - 1]
    if (!activityState) return null
    const activity = allDestinationActivities().find(entry => entry.id === activityState.activityId)
    return activity ? { activity, state: activityState } : null
  }, [state.activities])

  const drawerActive = drawer !== null
  const paused = screen !== 'play' || drawerActive || craftingStationOpen !== null || pauseOpen
  const titleResumeHint = useMemo(() => {
    if (screen !== 'title') return ''
    const saved = readResumeSave()
    if (!saved) return ''
    const clockInfo = clockState(saved.laneSeconds ?? 0)
    const nearPlace = locationIdNear(saved.x, saved.z)
    return `Resumes Day ${clockInfo.dayIndex + 1} · ${clockInfo.label} · ${nearPlace.label}${saved.vehicle?.driving ? ' · driving' : ''}`
  }, [screen])

  const worldObjectPort = useMemo(
    () => ({ list: runtime.gateway.worldObjects.list, interact: runtime.gateway.worldObjects.interact }),
    [runtime],
  )

  const vehiclePort = useMemo(
    () => ({
      getSession: () => runtime.gateway.vehicles.getSession(),
      postSession: (action: 'enter' | 'exit' | 'heartbeat' | 'release', snap: { x: number; z: number; yaw: number }) =>
        runtime.gateway.vehicles.postSession(action, snap),
    }),
    [runtime],
  )

  const clockPort = useMemo(
    () => ({ anchor: () => runtime.gateway.progression.anchorClock?.() ?? Promise.resolve({}) }),
    [runtime],
  )

  const venueNpcPort = useMemo(
    () => ({
      load: async () => {
        const state = await runtime.gateway.world.loadWorldState()
        return (state?.venue_npc_state ?? null) as Record<string, unknown> | null
      },
      save: (snapshot: Record<string, unknown>) => runtime.gateway.world.saveVenueNpcState(snapshot),
    }),
    [runtime],
  )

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
          <filter id="ory-cb-deutan"><feColorMatrix type="matrix" values="0.625 0.375 0 0 0  0.7 0.3 0 0 0  0 0 0 1 0" /></filter>
          <filter id="ory-cb-tritan"><feColorMatrix type="matrix" values="0.95 0.05 0 0 0  0 0.433 0.567 0 0  0 0 0 1 0" /></filter>
        </defs>
      </svg>
      {/* One renderer for every screen — the world never unmounts. */}
      <Suspense fallback={null}>
      <WorldCanvas
        avatar={avatarHex}
        look={screen === 'avatar' ? (avatar.starterPreview ?? outfit.look) : (outfit.previewLook ?? outfit.look)}
        mode={screen === 'play' ? (drawer === 'fitting' ? 'fitting' : (revealMode || (state.progression.result && drawer === 'challenge')) ? 'reveal' : 'play') : screen}
        paused={paused}
        onNear={target => runtime.dispatch({ type: 'interaction.nearChanged', near: target })}
        onInteract={handleWorldInteract}
        craftingNodes={craftingState?.nodes ?? []}
        craftingStations={craftingState?.stations ?? []}
        onStationNear={setStationNear}
        onPosition={(x, z, yaw, pitch) => {
          playerPosRef.current = { x, z, yaw }
          runtime.dispatch({ type: 'player.moved', x, z, yaw, pitch })
          notePlayerAt(x, z, yaw)
        }}
        onClock={info => runtime.dispatch({ type: 'clock.changed', clock: info })}
        onNpcNear={npc => runtime.dispatch({ type: 'interaction.npcNearChanged', npc })}
        onTalkNpc={() => { setTalkNonce(nonce => nonce + 1); runtime.talkToNpc() }}
        onSeatPrompt={prompt => runtime.dispatch({ type: 'interaction.seatPromptChanged', prompt })}
        onBump={bumpInto}
        seatToggle={interaction.seatToggle}
        carToggle={interaction.carToggle}
        quality={resolvedQuality}
        onQualityEffective={onQualityEffective}
        photoFov={ui.photo.fov}
        photoToggle={ui.photo.toggle}
        onCameraMode={mode => runtime.dispatch({ type: 'cameraMode.changed', mode })}
        emoteRequest={ui.emoteRequest}
        onFootstep={surface => audioEngine.playFootstep(surface)}
        lunaAppearance={companion.lunaAppearance ?? undefined}
        pet={companion.pet}
        waypoint={destination.navigationTarget ?? missionLocation}
        baseFov={gameSettings.baseFov}
        lookSensitivity={gameSettings.sensitivity}
        interactKey={gameSettings.interactKey}
        keyBindings={keyBindingsOf(gameSettings)}
        southpaw={gameSettings.southpaw}
        teleportRequest={destination.teleportRequest}
        resumeVehicle={initialResume?.vehicle ?? null}
        resumeClockSeconds={initialResume?.laneSeconds ?? null}
        resumeCameraMode={initialResume?.cameraMode ?? null}
        resumePitch={initialResume?.pitch ?? null}
        resumeSeat={initialResume?.seat ?? null}
        resumePlace={initialResume?.place ?? null}
        travelRequest={destination.travelRequest}
        venueToggle={interaction.venueToggle}
        worldObjectPort={worldObjectPort}
        vehiclePort={vehiclePort}
        venueNpcPort={venueNpcPort}
        clockPort={clockPort}
        lunaAutonomyPort={runtime.gateway.lunaAutonomy
          ? { context: (input: Parameters<typeof runtime.gateway.lunaAutonomy.context>[0]) => runtime.gateway.lunaAutonomy.context(input) }
          : undefined}
        onLunaSpeech={text => runtime.speakProactiveLuna(text)}
        onPlace={info => runtime.dispatch(info ? { type: 'destination.entered', place: info } : { type: 'destination.exited' })}
        onNotice={message => runtime.dispatch({ type: 'luna.spoke', text: message })}
        onVenueNear={info => runtime.dispatch({ type: 'interaction.venueNearChanged', info })}
        onVenueInteract={info => runtime.handleVenueInteract(info)}
        onSeatChange={seat => runtime.dispatch({ type: 'player.seatedChanged', seat })}
        onVehicleChange={vehicle => runtime.dispatch({ type: 'vehicle.changed', vehicle })}
        colourBlind={gameSettings.colourBlind}
        remotePlayers={presence.players}
        remoteEmotes={presence.remoteEmotes}
        remoteObjects={presence.remoteObjects}
        onVenueObjectChange={(objectKey, kind, objectState, version) => presence.sendObjectState(objectKey, kind, objectState, version)}
        onDrivingChange={next => {
          runtime.dispatch({ type: 'driving.changed', driving: next })
          if (next) {
            try { globalThis.localStorage?.setItem('ory-drove', '1') } catch { /* session only */ }
          }
        }}
        echoes={echoViews}
        echoReducedMotion={echoReducedMotion || settings.reducedMotion}
        onEchoNear={setEchoNear}
        onEchoInspect={inspectEcho}
        furniture={activeHome?.furniture ?? []}
        homeFloors={activeHome?.floors ?? []}
        homeVerticalLinks={activeHome?.verticalLinks ?? []}
        homeRooms={activeHome?.rooms ?? []}
        wallPaint={activeHome?.wallColors}
        floorStyle={activeHome?.floorStyle}
        lightingPreset={activeHome?.lighting}
        roomLighting={activeHome?.roomLighting}
        photoStudio={Object.values(activeHome?.roomFunctions ?? {}).includes('studio')
          || (activeHome?.rooms ?? []).some(room => room.function === 'studio')}
        npcDepth={state.npcDepth}
      />
      </Suspense>
      {screen === 'play' && (
        <>
          <SideBar state={server} active={drawer} onOpen={id => runtime.openDrawer(id)} />
          <Hud
            objective={objective}
            luna={companion.lunaLine}
            near={interaction.near}
            player={player}
            waypoint={destination.navigationTarget ?? missionLocation}
            distance={completed || place ? 0 : distance}
            completed={completed}
            nearLabel={interaction.venueNear ? interaction.venueNear.label : null}
            stationPrompt={stationNear && (interaction.near === 'resource' || interaction.near === 'station') ? stationNear.label : null}
            onInteract={() => {
              if (interaction.venueNear) {
                runtime.dispatch({ type: 'ui.venueToggled' })
                return
              }
              handleWorldInteract(interaction.near)
            }}
            laneTime={clock}
            npcPrompt={interaction.npcNear && !interaction.near ? interaction.npcNear.name : null}
            seatPrompt={interaction.seatPrompt}
            emoteOpen={ui.emoteOpen}
            onToggleEmotes={() => runtime.dispatch({ type: 'ui.emoteOpenChanged', open: !ui.emoteOpen })}
            onEmote={handleEmote}
            cameraMode={player.cameraMode}
            photoFov={ui.photo.fov}
            onPhotoFov={fov => runtime.dispatch({ type: 'ui.photoChanged', patch: { fov } })}
            onExitPhoto={() => runtime.dispatch({ type: 'ui.photoToggled' })}
            onCapture={() => void runtime.capturePhoto()}
            photoFilter={ui.photo.filter}
            onPhotoFilter={filter => runtime.dispatch({ type: 'ui.photoChanged', patch: { filter } })}
            photoSticker={ui.photo.sticker}
            onPhotoSticker={sticker => runtime.dispatch({ type: 'ui.photoChanged', patch: { sticker } })}
            onPresentLook={() => runtime.openDrawer('challenge')}
            canPresentLook={canPresentNow && !state.progression.result && drawer !== 'challenge'}
            missionSecondsLeft={mission?.status === 'accepted' ? missionSecondsLeftValue : null}
          />
          {activeActivity && !drawerActive && (
            <ActivityPanel runtime={runtime} activity={activeActivity.activity} state={activeActivity.state} />
          )}
          <CoinArc flyKey={ui.coinFlyKey} />
          <DailyGoalsCard state={localGoals} />
          <WorldSimulationPanel />
          <MultiplayerStatusPanel />
          <MultiplayerInstancesPanel />
          <MultiplayerReconnectPanel />
          <PauseMenu
            open={pauseOpen}
            isGuest={isGuest}
            onResume={() => setPauseOpen(false)}
            onOpenSettings={() => { setPauseOpen(false); runtime.openDrawer('settings') }}
            onSaveAndTitle={() => {
              writeResumeSave(runtime.resumeSnapshot())
              setPauseOpen(false)
              runtime.dispatch({ type: 'screen.changed', screen: 'title' })
            }}
          />
          {stationNear && !craftingStationOpen && (
            <div role="status" aria-label="Station prompt" className="ory-station-prompt">
              E · {stationNear.label}
            </div>
          )}
          {echoNear && !echoInspect && (
            <button
              type="button"
              data-testid="echo-near-prompt"
              onClick={() => inspectEcho(echoNear)}
              style={{
                position: 'absolute', bottom: 96, left: '50%', transform: 'translateX(-50%)',
                zIndex: 38, border: '1px solid rgba(159,232,255,0.55)', borderRadius: 999,
                background: 'rgba(12,18,28,0.9)', color: '#dff6ff', padding: '8px 16px',
                cursor: 'pointer', fontSize: 13, boxShadow: '0 8px 26px rgba(0,0,0,0.4)',
              }}
            >
              ✦ Inspect Echo · {echoNear.age_label}
            </button>
          )}
          {!echoInspect && (
            <button
              type="button"
              data-testid="echo-privacy-toggle"
              onClick={() => setEchoPrivacyOpen(open => !open)}
              style={{
                position: 'absolute', right: 18, bottom: 18, zIndex: 38,
                border: '1px solid rgba(159,232,255,0.3)', borderRadius: 999,
                background: 'rgba(12,18,28,0.82)', color: '#bfe9f7', padding: '6px 12px',
                cursor: 'pointer', fontSize: 11,
              }}
            >
              Echoes {echoEnabled ? 'on' : 'off'}
            </button>
          )}
          {echoPrivacyOpen && !echoInspect && (
            <div
              data-testid="echo-privacy-panel"
              style={{
                position: 'absolute', right: 18, bottom: 54, width: 280, zIndex: 39,
                background: 'rgba(12,18,28,0.95)', border: '1px solid rgba(159,232,255,0.35)',
                borderRadius: 12, padding: 14, color: '#e6f4ff', fontSize: 12,
              }}
            >
              <strong>Echo privacy</strong>
              <p style={{ opacity: 0.75, margin: '6px 0 10px' }}>
                Places you linger keep an anonymous echo of your outfit and activity. No names or photos.
              </p>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
                <input type="checkbox" checked={echoEnabled} onChange={event => {
                  const enabled = event.target.checked
                  setEchoEnabled(enabled)
                  void runtime.gateway.echoes.updateSettings({ enabled }).catch(() => setEchoEnabled(!enabled))
                }} />
                Record my echoes
              </label>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
                <input type="checkbox" checked={echoHomeEnabled} onChange={event => {
                  const homeEnabled = event.target.checked
                  setEchoHomeEnabled(homeEnabled)
                  void runtime.gateway.echoes.updateSettings({ home_enabled: homeEnabled }).catch(() => setEchoHomeEnabled(!homeEnabled))
                }} />
                Allow echoes inside my home
              </label>
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 10 }}>
                <input type="checkbox" checked={echoReducedMotion} onChange={event => {
                  const reduced = event.target.checked
                  setEchoReducedMotion(reduced)
                  void runtime.gateway.echoes.updateSettings({ reduced_motion: reduced }).catch(() => setEchoReducedMotion(!reduced))
                }} />
                Hold echo ghosts still (reduced motion)
              </label>
              <button
                type="button"
                data-testid="echo-forget"
                style={{ border: '1px solid rgba(255,160,160,0.5)', background: 'rgba(255,120,120,0.12)', color: '#ffd7d7', borderRadius: 8, padding: '6px 10px', cursor: 'pointer' }}
                onClick={forgetEchoes}
              >
                Forget my echoes
              </button>
            </div>
          )}
          {echoInspect && (
            <EchoPanel
              inspect={echoInspect}
              onClose={() => setEchoInspect(null)}
              onTryLook={tryEchoLook}
              onSave={saveEcho}
              onReport={reportEcho}
            />
          )}
          {ui.caption && gameSettings.captions && (
            <div key={ui.caption.key} className="ory-caption" role="status" aria-live="polite">{ui.caption.text}</div>
          )}
          <IntroCards
            step={ui.introStep}
            onNext={() => runtime.dispatch({ type: 'ui.introChanged', step: ui.introStep + 1 })}
            onDone={() => {
              runtime.dispatch({ type: 'ui.introChanged', step: 0 })
              try { globalThis.localStorage?.setItem('ory-intro-seen', '1') } catch { /* session only */ }
            }}
          />
          {ui.seasonCard && <SeasonCard season={ui.seasonCard} />}
          <EdgeGlow glowKey={ui.edgeGlowKey} />
          <div className="ory-game-top">
            <span className="ory-brand">ORVYNE</span>
            <button type="button" className="ory-signout-mini" onClick={() => setPauseOpen(true)} aria-label="Pause menu">☰ Menu</button>
            <button type="button" className="ory-signout-mini" onClick={() => { clearResumeSave(); void logout() }}>Sign out</button>
          </div>
        </>
      )}

      {ui.hydrating && <LoadingPanel />}

      {screen === 'title' && (
        <TitleScreen
          savedName={avatar.saved ? avatar.name : ''}
          canContinue={Boolean(user)}
          onNew={() => runtime.dispatch({ type: 'screen.changed', screen: 'avatar' })}
          onContinue={() => runtime.dispatch({ type: 'screen.changed', screen: avatar.saved ? 'arrive' : 'avatar' })}
          onSettings={() => runtime.openDrawer('settings')}
          resumeHint={titleResumeHint}
        />
      )}
      {screen === 'avatar' && (
        <AvatarScreen
          initialName={avatar.name}
          initialType={avatar.props.type}
          initialPrimary={hex(avatar.props.primary)}
          initialSecondary={hex(avatar.props.secondary)}
          initialHeight={avatar.previewScale.height}
          initialBuild={avatar.previewScale.build}
          initialSpec={avatar.props.modelSpec ?? null}
          onScaleChange={(h, b) => runtime.choosePreviewScale(h, b)}
          onPreviewLook={(look: Look | null) => runtime.dispatch({ type: 'avatar.starterPreviewChanged', look })}
          onPreviewAvatar={patch => runtime.dispatch({ type: 'avatar.changed', avatar: { ...avatar.props, ...patch } })}
          onSave={input => (isGuest ? saveGuestAvatar(input) : runtime.saveAvatar(input))}
          onBack={() => runtime.dispatch({ type: 'screen.changed', screen: 'title' })}
        />
      )}
      {screen === 'arrive' && <ArrivalScreen onEnter={enterPlay} />}

      {screen === 'play' && ui.briefing && ui.introStep === 0 && mission && !completed && (
        <MissionBriefing
          mission={mission}
          onOpenMission={() => { runtime.dispatch({ type: 'ui.briefingChanged', briefing: false }); runtime.openDrawer('missions') }}
          onExplore={() => runtime.dispatch({ type: 'ui.briefingChanged', briefing: false })}
        />
      )}

      {craftingStationOpen && (
        <StationWorkspace station={craftingStationOpen.station} onClose={() => setCraftingStationOpen(null)}>
          <CraftingPanel
            station={craftingStationOpen.station}
            stationId={craftingStationOpen.stationId}
            state={craftingState ?? emptyCraftingState()}
            message={craftingMessage}
            onStart={(recipeId, stationId) => void startCraftJob(recipeId, stationId, craftingStationOpen.x, craftingStationOpen.z)}
            onCancel={jobId => void cancelCraftJob(jobId)}
            onComplete={jobId => void completeCraftJob(jobId)}
          />
        </StationWorkspace>
      )}

      <Drawers
        drawer={drawer}
        state={server}
        look={drawer === 'mirror' ? outfit.draftLook : drawer === 'fitting' ? (outfit.previewLook ?? outfit.look) : outfit.look}
        busy={ui.busy}
        error={ui.error}
        result={state.progression.result}
        onClose={() => {
          runtime.dispatch({ type: 'drawer.closed' })
          if (drawer === 'fitting') runtime.dispatch({ type: 'outfit.previewChanged', look: null })
        }}
        onOpen={id => runtime.openDrawer(id)}
        onPickLook={look => runtime.pickLook(look)}
        onConfirmLook={() => void runtime.confirmLook()}
        onSubmit={() => {
          if (canPresentNow && !state.progression.result) {
            setRevealMode(true)
            playChime('interact', !soundOn)
            runtime.dispatch({ type: 'luna.spoke', text: 'Luna: "Runway reveal… hold that pose."' })
            globalThis.setTimeout(() => {
              setRevealMode(false)
              void runtime.submitMission()
            }, 1800)
          } else {
            void runtime.submitMission()
          }
        }}
        secondsLeft={missionSecondsLeftValue}
        soundOn={soundOn}
        onToggleSound={on => runtime.toggleSound(on)}
        onUpdateAvatar={() => {
          runtime.dispatch({ type: 'drawer.closed' })
          runtime.dispatch({ type: 'screen.changed', screen: 'avatar' })
        }}
        isGuest={isGuest}
        onSignOut={() => { clearResumeSave(); void logout() }}
        onDownloadData={handleDownloadData}
        onDeleteAvatar={handleDeleteAvatar}
        onDeleteAccount={handleDeleteAccount}
        onChangePassword={handleChangePassword}
        onListSessions={handleListSessions}
        onRevokeSession={handleRevokeSession}
        onClearGuestSave={handleClearGuestSave}
        qualityTier={settings.qualityTier}
        effectiveTier={settings.effectiveTier}
        onQualityTier={tier => runtime.chooseQualityTier(tier)}
        audioSettings={settings.audio}
        gameSettings={gameSettings}
        onGameSettings={next => runtime.chooseGameSettings(next)}
        onAudioSettings={next => runtime.chooseAudioSettings(next)}
        lunaVoice={settings.lunaVoice}
        onLunaVoice={next => runtime.chooseLunaVoice(next)}
        onTestLunaVoice={() => speakLuna('Hello, traveller. Luna at your side.', { ...settings.lunaVoice, enabled: true })}
        onAcceptMission={id => runtime.acceptMissionById(id)}
        wardrobeVersion={outfit.wardrobeVersion}
        onWearWardrobe={next => void runtime.wearFromWardrobe(next)}
        previewLook={outfit.previewLook}
        avatarBuild={avatar.previewScale.build}
        avatarBody={avatar.props.modelSpec?.body}
        onTryPiece={piece => runtime.tryOnPiece(piece)}
        onClearPreview={() => runtime.dispatch({ type: 'outfit.previewChanged', look: null })}
        onWearPreview={() => void runtime.wearPreview()}
        onFashionChanged={() => runtime.fashionChanged()}
        laneHour={clock?.hour ?? 12}
        laneDayIndex={clock?.dayIndex ?? 0}
        playerPos={{ x: player.x, z: player.z }}
        petsCount={companion.petsCount}
        capturesCount={companion.capturesCount}
        onPetChanged={next => {
          runtime.dispatch({ type: 'companion.petRowChanged', pet: next as PetRow | null })
          void runtime.gateway.social.listPets()
            .then(list => runtime.dispatch({ type: 'companion.countsChanged', petsCount: list.length }))
            .catch(() => undefined)
        }}
        laneWeather={clock?.weather ?? 'clear'}
        laneIsNight={clock?.isNight ?? false}
        styleTab={ui.styleTab}
        onStyleTab={tab => runtime.dispatch({ type: 'ui.styleTabChanged', tab })}
        onSay={text => runtime.dispatch({ type: 'luna.spoke', text })}
        onEmote={emote => handleEmote(emote)}
        onOpenPhoto={() => { runtime.dispatch({ type: 'drawer.closed' }); runtime.dispatch({ type: 'ui.photoToggled' }) }}
        homeBuild={activeHome}
        onHomeChanged={build => runtime.applyHomeChanged(build)}
        homeReadOnly={Boolean(home.visitingBuild && !home.visitingBuild.can_edit)}
        homeHostName={visiting?.hostName}
        iconModeUnlocked={(server?.unlocks ?? []).some(u => u.key === 'title:lane-icon')}
        onTravel={placeTo => runtime.travelToPlace(placeTo)}
        visitingSessionId={visiting?.sessionId ?? null}
        onEndVisit={() => runtime.endVisit(preVisitPosRef.current)}
        onVisitHome={async (hostId, sessionId, hostName) => {
          preVisitPosRef.current = { ...playerPosRef.current }
          await runtime.visitHome(hostId, sessionId, hostName)
        }}
        onImportCreationToHome={(items, title) => runtime.importCreationToHome(items, title)}
        homeImportDisabled={Boolean(home.visitingBuild)}
        craftingState={craftingState}
        craftingMessage={craftingMessage}
        onCraftStart={(recipeId, stationId) => void startCraftJob(recipeId, stationId)}
        onCraftCancel={jobId => void cancelCraftJob(jobId)}
        onCraftComplete={jobId => void completeCraftJob(jobId)}
        onPlaceInventoryItem={placeInventoryItem}
        ownedItems={state.inventory.ownedItems}
        mallProducts={state.inventory.mallCatalog}
        onLunaWorldChanged={() => runtime.refreshAfterLunaAction()}
        onLunaAppearance={appearance => runtime.dispatch({ type: 'companion.lunaAppearanceChanged', appearance })}
        onNavigate={locationId => runtime.navigateGuidance(locationId)}
        placeId={place?.destinationId ?? null}
        onDestinationTravel={destinationId => runtime.travelToDestination(destinationId)}
        onDestinationGuide={destinationId => runtime.guideToDestination(destinationId)}
        presence={{
          connected: presence.connected,
          players: presence.players,
          messages: presence.messages,
          activity: presence.activity,
          note: presence.note || multiplayer.note,
          onChat: text => presence.sendChat(text),
          onEmote: wire => handleEmote(
            wire === 'dance' ? 'dance' : wire === 'bow' || wire === 'clap' ? 'pose' : wire === 'laugh' ? 'twirl' : 'wave',
          ),
          onStartActivity: kind => {
            recordNpcWorldEvent({
              kind: 'activity',
              label: `started a ${kind.replace(/_/g, ' ')} activity`,
              day: clock?.dayIndex ?? null,
              location: place?.name ?? 'the Lane',
            })
            presence.startActivity(kind)
          },
          onJoinActivity: id => {
            recordNpcWorldEvent({
              kind: 'activity',
              label: 'joined a shared world activity',
              day: clock?.dayIndex ?? null,
              location: place?.name ?? 'the Lane',
            })
            presence.joinActivity(id)
          },
          onActivityAction: (action, id) => {
            if (action === 'finish') {
              recordNpcWorldEvent({
                kind: 'activity',
                label: 'finished a shared world activity',
                day: clock?.dayIndex ?? null,
                location: place?.name ?? 'the Lane',
              })
              presence.finishActivity(id)
            } else presence.leaveActivity(id)
          },
        }}
      />

      {screen === 'play' && ui.morningDay !== null && !drawerActive && !canPresentNow && ui.introStep === 0 && !ui.briefing && (
        <div className="ory-morning-card" role="status">
          <div className="ory-morning-copy">
            <p>
              <small>Luna · What to wear today</small>
              Day {ui.morningDay + 1} · {clock?.weather ?? 'clear'} on the Lane
            </p>
            {ui.morningForecast?.headline && <p className="ory-morning-headline">{ui.morningForecast.headline}</p>}
            {ui.morningForecast?.palette && ui.morningForecast.palette.length > 0 && (
              <span className="ory-style-swatches" aria-label="Today's palette hint">
                {ui.morningForecast.palette.map(color => (
                  <i key={color} style={{ background: color, width: 18, height: 18 }} title={color} />
                ))}
              </span>
            )}
          </div>
          <button
            type="button" className="ory-btn ory-btn--primary"
            onClick={() => {
              runtime.dispatch({ type: 'ui.styleTabChanged', tab: 'forecast' })
              runtime.dispatch({ type: 'ui.morningChanged', day: null })
              runtime.openDrawer('style')
            }}
          >
            Today’s forecast
          </button>
          <button type="button" className="ory-morning-close" aria-label="Dismiss forecast card" onClick={() => runtime.dispatch({ type: 'ui.morningChanged', day: null })}>×</button>
        </div>
      )}

      {/* Guests have no gateway session: its 401s are expected, not actionable errors. */}
      {ui.error && screen === 'play' && !drawerActive && !isGuest && (
        <div className="ory-toast ory-toast--error" role="alert">{ui.error}</div>
      )}
      {ui.busy && screen === 'play' && !drawerActive && (
        <div className="ory-toast" role="status">Talking to the gateway…</div>
      )}
    </div>
  )
}


export default function OrvyneGame() {
  return (
    <AuthProvider>
      <Gate>
        <GameRuntimeProvider>
          <GameShell />
        </GameRuntimeProvider>
      </Gate>
    </AuthProvider>
  )
}

