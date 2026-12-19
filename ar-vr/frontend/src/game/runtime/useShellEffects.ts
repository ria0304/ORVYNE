/**
 * Shell side-effects extracted from OrvyneGame: audio buses + captions,
 * Luna voice/briefing/proactive/morning forecast, season cards, resume-save
 * flushing, and the one-time hydration. All of them read/write through the
 * GameRuntime dispatch path — none owns feature state locally anymore.
 */
import { useEffect, useRef } from 'react'
import { audioEngine, moodForContext, venueAmbienceFor } from '../../lib/audioEngine'
import { rumbleGamepad } from '../../lib/haptics'
import { seasonForDay } from '../world/trend'
import { captionForChime, writeResumeSave } from '../settings'
import { briefingSpeech, formatLunaBriefing, normalizeBriefing } from '../../lib/lunaBriefing'
import { speakLuna } from '../luna/lunaVoice'
import { useGameRuntime, useGameState } from './useGameRuntime'
import { selectActiveMission, selectUnlockedCount } from './gameState'

export function useShellEffects(): void {
  const runtime = useGameRuntime()
  const state = useGameState()
  const { screen, drawer } = state.ui
  const clock = state.clock
  const place = state.destination.place
  const driving = state.player.driving
  const audioSettings = state.settings.audio
  const gameSettings = state.settings.game
  const lunaLine = state.companion.lunaLine
  const unlockedCount = selectUnlockedCount(state)
  const mission = selectActiveMission(state)
  const missionStatus = mission?.status ?? null
  const hasLook = Boolean(state.outfit.look)
  const vehicle = state.player.vehicle

  const hydratedRef = useRef(false)
  const prevLunaRef = useRef<string | null>(null)
  const prevUnlockedRef = useRef<number | null>(null)
  const prevSeasonRef = useRef<string | null>(null)
  const prevWeatherRef = useRef<string | null>(null)
  const briefedDayRef = useRef<number | null>(null)
  const lastProactiveRef = useRef(0)
  const morningSeenRef = useRef<Set<number>>(new Set())
  const lastMoveRef = useRef({ x: state.player.x, z: state.player.z, at: Date.now() })
  const captionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const showCaption = (text: string) => {
    if (!runtime.getState().settings.game.captions) return
    runtime.dispatch({ type: 'ui.captionShown', text, key: Date.now() })
    if (captionTimerRef.current) clearTimeout(captionTimerRef.current)
    captionTimerRef.current = setTimeout(() => runtime.dispatch({ type: 'ui.captionCleared' }), 3500)
  }
  const showCaptionRef = useRef(showCaption)
  showCaptionRef.current = showCaption

  // One-time hydration: identity + outfit + progression, then companion data.
  useEffect(() => {
    if (hydratedRef.current) return
    hydratedRef.current = true
    void runtime.hydrate()
    void runtime.loadCompanionData()
  }, [runtime])

  // Reduced-motion changes feed the quality resolver.
  useEffect(() => {
    if (typeof globalThis.matchMedia !== 'function') return
    const query = globalThis.matchMedia('(prefers-reduced-motion: reduce)')
    const onChange = () => runtime.dispatch({ type: 'settings.reducedMotionChanged', reduced: query.matches })
    query.addEventListener?.('change', onChange)
    return () => query.removeEventListener?.('change', onChange)
  }, [runtime])

  // Speak new Luna lines when voice is on (never the very first line).
  useEffect(() => {
    const prev = prevLunaRef.current
    prevLunaRef.current = lunaLine
    if (prev === null || prev === lunaLine) return
    speakLuna(lunaLine, runtime.getState().settings.lunaVoice)
  }, [lunaLine, runtime])

  // Edge glow when the Codex grows (new achievement discovered).
  useEffect(() => {
    const prev = prevUnlockedRef.current
    prevUnlockedRef.current = unlockedCount
    if (prev !== null && unlockedCount > prev) {
      runtime.dispatch({ type: 'ui.rewardFx', glow: true })
      rumbleGamepad('tap')
    }
  }, [unlockedCount, runtime])

  // Accessibility text scale on the document root.
  useEffect(() => {
    document.documentElement.style.fontSize = `${(16 * gameSettings.textScale) / 100}px`
    return () => { document.documentElement.style.fontSize = '' }
  }, [gameSettings.textScale])

  // Resume save flush (8 s interval + page-hide), read fresh from the store.
  useEffect(() => {
    if (screen !== 'play') return
    const flush = () => writeResumeSave(runtime.resumeSnapshot())
    const id = globalThis.setInterval(flush, 8000)
    const onVisibility = () => { if (document.visibilityState === 'hidden') flush() }
    globalThis.addEventListener('pagehide', flush)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      globalThis.clearInterval(id)
      globalThis.removeEventListener('pagehide', flush)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [screen, runtime])

  useEffect(() => {
    if (screen !== 'play' || !vehicle) return
    writeResumeSave(runtime.resumeSnapshot())
  }, [vehicle, screen, runtime])

  // Audio unlocks on the first gesture (browser autoplay rules).
  useEffect(() => {
    const unlock = () => audioEngine.unlock()
    globalThis.addEventListener('pointerdown', unlock)
    globalThis.addEventListener('keydown', unlock)
    return () => {
      globalThis.removeEventListener('pointerdown', unlock)
      globalThis.removeEventListener('keydown', unlock)
    }
  }, [])

  // Music mood follows driving / venue ambience / night+drawer; rain muffles indoors.
  useEffect(() => {
    const venue = place ? venueAmbienceFor(place.category) : null
    audioEngine.setMood(driving ? 'upbeat' : venue ? venue.mood : moodForContext({ isNight: clock?.isNight ?? false, drawer }))
    audioEngine.setChatterRate(venue ? venue.chatterRate : 0.12)
  }, [clock?.isNight, drawer, driving, place?.destinationId, place?.category]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    audioEngine.setRain(clock?.weather === 'rain' && !place)
  }, [clock?.weather, place?.destinationId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    audioEngine.setMasterMuted(gameSettings.muteAudio)
  }, [gameSettings.muteAudio])

  // Caption listener for chimes + weather turns.
  useEffect(() => {
    audioEngine.setChimeListener(kind => showCaptionRef.current(captionForChime(kind)))
    return () => audioEngine.setChimeListener(null)
  }, [])

  useEffect(() => {
    const weather = clock?.weather
    if (!weather) return
    const prev = prevWeatherRef.current
    prevWeatherRef.current = weather
    if (prev === null || prev === weather) return
    if (weather === 'rain') showCaptionRef.current('[rain begins — patter on the Lane]')
    else if (prev === 'rain') showCaptionRef.current('[rain eases]')
  }, [clock?.weather])

  // Season turns: card + auto-composed magazine cover.
  useEffect(() => {
    if (!clock) return
    const season = seasonForDay(clock.dayIndex)
    const prev = prevSeasonRef.current
    prevSeasonRef.current = season
    if (prev === null || prev === season) return
    runtime.dispatch({ type: 'ui.seasonCardChanged', season })
    runtime.gateway.style.generateMagazine(false)
      .then(next => {
        if (!next.replayed) {
          runtime.dispatch({ type: 'luna.spoke', text: `A new season, a new cover — "${next.cover.headline}". Find it in the Magazine tab.` })
        }
      })
      .catch(() => undefined)
    const id = globalThis.setTimeout(() => runtime.dispatch({ type: 'ui.seasonCardChanged', season: null }), 3400)
    return () => globalThis.clearTimeout(id)
  }, [clock?.dayIndex, runtime]) // eslint-disable-line react-hooks/exhaustive-deps

  // Tell the gateway Luna where we are.
  useEffect(() => {
    if (screen !== 'play') return
    const s = runtime.getState()
    const insideHome = s.player.x >= -5 && s.player.x <= 5 && s.player.z >= 2 && s.player.z <= 20
    runtime.gateway.luna.setZone(s.destination.place ? `venue:${s.destination.place.destinationId}` : insideHome ? 'home' : 'orvyne-lane')
  }, [screen, state.player.x, state.player.z, place, runtime])

  // Delight: Luna hums after ~25s idle.
  useEffect(() => {
    const moved = Math.hypot(state.player.x - lastMoveRef.current.x, state.player.z - lastMoveRef.current.z)
    if (moved > 0.6) lastMoveRef.current = { x: state.player.x, z: state.player.z, at: Date.now() }
  }, [state.player.x, state.player.z])

  useEffect(() => {
    if (screen !== 'play') return
    const id = globalThis.setInterval(() => {
      if (runtime.getState().ui.drawer) return
      if (Date.now() - lastMoveRef.current.at > 25000 && audioEngine.hum()) {
        if (runtime.speakProactiveLuna('Luna: “♪ ∼ ♪”')) {
          lastMoveRef.current.at = Date.now()
        }
      }
    }, 5000)
    return () => globalThis.clearInterval(id)
  }, [screen, runtime])

  // Daily Luna briefing (once per Lane day).
  useEffect(() => {
    if (screen !== 'play' || !clock || briefedDayRef.current === clock.dayIndex) return
    briefedDayRef.current = clock.dayIndex
    runtime.gateway.luna.briefing()
      .then(data => {
        const briefing = normalizeBriefing(data)
        const text = briefing ? briefingSpeech(briefing) : formatLunaBriefing(data)
        if (text) runtime.dispatch({ type: 'luna.spoke', text: `Luna: “${text}”` })
      })
      .catch(() => undefined)
  }, [screen, clock?.dayIndex, runtime]) // eslint-disable-line react-hooks/exhaustive-deps

  // Proactive Luna suggestions, sparingly.
  useEffect(() => {
    if (screen !== 'play' || drawer) return
    const id = globalThis.setInterval(() => {
      const now = Date.now()
      if (now - lastProactiveRef.current < 180000) return
      runtime.gateway.luna.proactive()
        .then(response => {
          const first = response.suggestions?.[0]
          if (first && runtime.speakProactiveLuna(`Luna: “${first.body}”`)) {
            lastProactiveRef.current = now
          }
        })
        .catch(() => undefined)
    }, 45000)
    return () => globalThis.clearInterval(id)
  }, [screen, drawer, runtime])

  // Morning outfit-weather card, once per Lane day.
  useEffect(() => {
    if (!clock || screen !== 'play') return
    const day = clock.dayIndex
    if (morningSeenRef.current.has(day)) return
    morningSeenRef.current.add(day)
    runtime.dispatch({ type: 'ui.morningChanged', day, forecast: null })
    const weatherLabel = clock.weather === 'rain' ? 'rain' : clock.weather === 'cloudy' ? 'cloud' : 'clear skies'
    runtime.dispatch({ type: 'luna.spoke', text: `Morning on the Lane — ${weatherLabel} today, Day ${day + 1}. Your wear forecast is ready in the Style drawer; dress for the sky and I'll rate it.` })
    let active = true
    runtime.gateway.style.getForecast(day, clock.weather)
      .then(next => {
        if (!active) return
        runtime.dispatch({ type: 'ui.morningChanged', day, forecast: { headline: next.headline, palette: next.palette_hint } })
        if (next.headline) runtime.dispatch({ type: 'luna.spoke', text: `Morning on the Lane — ${next.headline}` })
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [clock?.dayIndex, screen, runtime]) // eslint-disable-line react-hooks/exhaustive-deps

  // City-network guidance: keep the beacon (and autopilot) on the next street waypoint.
  const guidanceDestinationId = state.destination.guidanceDestinationId
  useEffect(() => {
    if (screen !== 'play' || !guidanceDestinationId) return
    const id = globalThis.setInterval(() => runtime.refreshGuidance(), 1500)
    return () => globalThis.clearInterval(id)
  }, [screen, guidanceDestinationId, runtime])

  // Auto-accept the available mission once play starts.
  useEffect(() => {
    runtime.maybeAutoAcceptMission()
  }, [screen, missionStatus, runtime])

  // Mission-stage Luna guidance.
  useEffect(() => {
    if (missionStatus === 'completed' && mission) {
      runtime.dispatch({ type: 'luna.spoke', text: `${mission.title} complete. The Lane will remember it — the Missions drawer holds the next chapter.` })
    } else if (missionStatus === 'accepted' && !hasLook && mission) {
      runtime.dispatch({ type: 'luna.spoke', text: `The mirror is on your left. Pick a look for ${mission.giver} — ${mission.dress_code.toLowerCase()}.` })
    } else if (missionStatus === 'accepted' && hasLook && mission) {
      runtime.dispatch({ type: 'luna.spoke', text: `${mission.location_label} is your stage. Head there and present the look.` })
    }
  }, [missionStatus, hasLook, mission?.title, mission?.giver, mission?.dress_code, mission?.location_label, runtime]) // eslint-disable-line react-hooks/exhaustive-deps

  // audioSettings kept referenced so its identity stays part of the slice contract.
  void audioSettings
}
