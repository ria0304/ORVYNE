/**
 * Echo shell hook (extracted from OrvyneGame): anchors, captured views and
 * the dwell sampler that records short walk-through echoes. Kept separate so
 * the game shell stays wiring.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { EchoSampler, type EchoAnchor, type EchoInspect, type EchoView } from '../world/echoes'
import type { Look } from '../state/types'
import type { GameRuntime } from './gameRuntime'

export function useEchoes(runtime: GameRuntime) {
  const [echoAnchors, setEchoAnchors] = useState<EchoAnchor[]>([])
  const [echoViews, setEchoViews] = useState<EchoView[]>([])
  const [echoNear, setEchoNear] = useState<EchoView | null>(null)
  const [echoInspect, setEchoInspect] = useState<EchoInspect | null>(null)
  const [echoEnabled, setEchoEnabled] = useState(true)
  const [echoHomeEnabled, setEchoHomeEnabled] = useState(false)
  const [echoReducedMotion, setEchoReducedMotion] = useState(false)
  const [echoPrivacyOpen, setEchoPrivacyOpen] = useState(false)
  const echoSamplerRef = useRef(new EchoSampler())
  const echoDwellRef = useRef<{ anchorId: string; startedAt: number } | null>(null)
  const echoCapturedRef = useRef(new Set<string>())
  const echoCaptureBusyRef = useRef(false)

  const refreshEchoes = useCallback(async () => {
    try {
      const rows = await runtime.gateway.echoes.list({ limit: 30 })
      setEchoViews(rows)
    } catch {
      // Offline: the world stays playable without echoes.
    }
  }, [runtime])

  useEffect(() => {
    let cancelled = false
    void runtime.gateway.echoes.anchors().then(rows => { if (!cancelled) setEchoAnchors(rows) }).catch(() => undefined)
    void runtime.gateway.echoes.settings().then(settings => {
      if (cancelled) return
      setEchoEnabled(settings.enabled)
      setEchoHomeEnabled(settings.home_enabled)
      setEchoReducedMotion(settings.reduced_motion)
    }).catch(() => undefined)
    void refreshEchoes()
    const timer = globalThis.setInterval(() => { void refreshEchoes() }, 20000)
    return () => { cancelled = true; globalThis.clearInterval(timer) }
  }, [refreshEchoes, runtime])

  const nearestEchoAnchor = useCallback((x: number, z: number): EchoAnchor | null => {
    let best: EchoAnchor | null = null
    let bestDistance = 3.2
    for (const anchor of echoAnchors) {
      const distance = Math.hypot(anchor.x - x, anchor.z - z)
      if (distance < bestDistance) {
        bestDistance = distance
        best = anchor
      }
    }
    return best
  }, [echoAnchors])

  const notePlayerAt = useCallback((x: number, z: number, yaw: number) => {
    const uiNow = runtime.getState().ui
    if (uiNow.screen !== 'play' || uiNow.drawer !== null) return
    const now = performance.now() / 1000
    echoSamplerRef.current.sample(now, { x, y: 0, z, yaw })
    const anchor = nearestEchoAnchor(x, z)
    if (!anchor) {
      echoDwellRef.current = null
      return
    }
    if (echoDwellRef.current?.anchorId !== anchor.anchor_id) {
      echoDwellRef.current = { anchorId: anchor.anchor_id, startedAt: now }
      echoSamplerRef.current.start(now)
      echoSamplerRef.current.sample(now, { x, y: 0, z, yaw })
      return
    }
    if (!echoEnabled || echoCaptureBusyRef.current) return
    if (now - echoDwellRef.current.startedAt < 4) return
    if (echoCapturedRef.current.has(anchor.anchor_id)) return
    const frames = echoSamplerRef.current.framesForUpload()
    if (frames.length < 2) return
    echoCapturedRef.current.add(anchor.anchor_id)
    echoCaptureBusyRef.current = true
    const activity = anchor.kind === 'venue' ? 'boutique_stage' : 'linger'
    void runtime.gateway.echoes.capture({ anchorId: anchor.anchor_id, activityId: activity, keyframes: frames })
      .then(() => refreshEchoes())
      .catch(() => { echoCapturedRef.current.delete(anchor.anchor_id) })
      .finally(() => { echoCaptureBusyRef.current = false })
  }, [echoEnabled, nearestEchoAnchor, refreshEchoes, runtime])

  const inspectEcho = useCallback((echo: EchoView) => {
    void runtime.gateway.echoes.inspect(echo.echo_id)
      .then(row => setEchoInspect(row))
      .catch(err => runtime.dispatch({ type: 'luna.spoke', text: `That echo slipped away: ${err instanceof Error ? err.message : 'unknown error'}` }))
  }, [runtime])

  const tryEchoLook = useCallback((inspect: EchoInspect) => {
    for (const item of inspect.try_on) {
      runtime.tryOnPiece({
        slot: (item.slot || 'top') as Look['items'][number]['slot'],
        category: item.category || 'clothing',
        item_id: item.item_id,
        name: item.name || item.item_id,
        color: item.color || '#6c5ce7',
      })
    }
    runtime.openDrawer('fitting')
    runtime.dispatch({ type: 'luna.spoke', text: 'I put the pieces you already own into the fitting room. The rest are listed with their real shops.' })
  }, [runtime])

  const saveEcho = useCallback((echoId: string) => {
    void runtime.gateway.echoes.save(echoId, true)
      .then(() => setEchoInspect(current => current && current.echo_id === echoId ? { ...current, saved_to_inspiration: true } : current))
      .catch(() => undefined)
  }, [runtime])

  const reportEcho = useCallback((echoId: string) => {
    void runtime.gateway.echoes.report(echoId)
      .then(() => {
        setEchoInspect(null)
        setEchoViews(rows => rows.filter(row => row.echo_id !== echoId))
        runtime.dispatch({ type: 'luna.spoke', text: 'Reported to the moderators. Thank you for keeping the Lane kind.' })
      })
      .catch(() => undefined)
  }, [runtime])

  const forgetEchoes = useCallback(() => {
    void runtime.gateway.echoes.forget().then(result => {
      setEchoViews(rows => rows.filter(row => !row.mine))
      runtime.dispatch({ type: 'luna.spoke', text: `Forgotten. ${result.forgotten} echo${result.forgotten === 1 ? '' : 's'} of yours left the Lane.` })
    }).catch(() => undefined)
  }, [runtime])

  return {
    forgetEchoes,
    echoViews,
    echoNear,
    setEchoNear,
    echoInspect,
    setEchoInspect,
    echoEnabled,
    setEchoEnabled,
    echoHomeEnabled,
    setEchoHomeEnabled,
    echoReducedMotion,
    setEchoReducedMotion,
    echoPrivacyOpen,
    setEchoPrivacyOpen,
    notePlayerAt,
    inspectEcho,
    tryEchoLook,
    saveEcho,
    reportEcho,
  }
}
