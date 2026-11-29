import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import type { LunaExpression } from '../lib/environment'
import type { LunaState } from '../lib/luna'

export type { LunaState } from '../lib/luna'

export interface LunaCommandResult {
  ok: boolean
  message: string
}

const INITIAL: LunaState = {
  isFollowing: true,
  currentExpression: 'idle',
  voiceVolume: 0.8,
  voiceMuted: false,
  battery: 100,
  zone: 'living_room',
  interactionStatus: 'idle',
  speechActive: false,
  speechText: '',
}

const backendPayload = (s: LunaState) => ({
  state: s.currentExpression,
  is_following: s.isFollowing,
  voice_volume: s.voiceVolume,
  voice_muted: s.voiceMuted,
  battery: s.battery,
  zone: s.zone,
  interaction_status: s.interactionStatus,
  speech_active: s.speechActive,
  speech_text: s.speechText,
})

const describe = (e: unknown) => (e instanceof Error ? e.message : String(e))

/**
 * The only owner of Luna's state. Commands write through to the authenticated
 * backend and roll back locally when the write fails, so the HUD never claims
 * a command succeeded when it did not.
 */
export function useLunaController() {
  const [lunaState, setLunaState] = useState<LunaState>(INITIAL)
  const [feedback, setFeedback] = useState('')
  const [busy, setBusy] = useState(false)
  const stateRef = useRef<LunaState>(INITIAL)
  const speechTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const speechIdRef = useRef(0)
  const statusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => { stateRef.current = lunaState }, [lunaState])

  useEffect(() => () => {
    if (speechTimerRef.current) clearTimeout(speechTimerRef.current)
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current)
  }, [])

  useEffect(() => {
    let alive = true
    api<Record<string, any>>('/api/luna/state/get_state')
      .then(data => {
        if (!alive || !data) return
        const next: LunaState = {
          ...stateRef.current,
          currentExpression: typeof data.state === 'string' ? data.state as LunaExpression : stateRef.current.currentExpression,
          isFollowing: typeof data.is_following === 'boolean' ? data.is_following : stateRef.current.isFollowing,
          voiceVolume: typeof data.voice_volume === 'number' ? data.voice_volume : stateRef.current.voiceVolume,
          voiceMuted: typeof data.voice_muted === 'boolean' ? data.voice_muted : stateRef.current.voiceMuted,
          battery: typeof data.battery === 'number' ? data.battery : stateRef.current.battery,
          zone: typeof data.zone === 'string' && data.zone ? data.zone : stateRef.current.zone,
        }
        stateRef.current = next
        setLunaState(next)
      })
      .catch(() => {
        if (alive) setFeedback('Luna status unavailable; showing local defaults.')
      })
    return () => { alive = false }
  }, [])

  const persist = useCallback(async (next: LunaState) => {
    await api('/api/luna/state/set_state', { method: 'POST', body: JSON.stringify(backendPayload(next)) })
  }, [])

  /** Apply a change locally and keep it only if the backend accepted it. */
  const commit = useCallback(async (patch: Partial<LunaState>, successMessage: string, failurePrefix = 'Luna command failed'): Promise<LunaCommandResult> => {
    const previous = stateRef.current
    const next = { ...previous, ...patch }
    stateRef.current = next
    setLunaState(next)
    try {
      await persist(next)
      setFeedback(successMessage)
      return { ok: true, message: successMessage }
    } catch (e) {
      stateRef.current = previous
      setLunaState(previous)
      const message = `${failurePrefix}: ${describe(e)}`
      setFeedback(message)
      return { ok: false, message }
    }
  }, [persist])

  const speak = useCallback((text: string) => {
    const synth = typeof window !== 'undefined' ? window.speechSynthesis : null
    const volume = stateRef.current.voiceMuted ? 0 : stateRef.current.voiceVolume

    speechIdRef.current++
    if (speechTimerRef.current) clearTimeout(speechTimerRef.current)
    synth?.cancel()

    const currentId = speechIdRef.current
    const showVisual = () => setLunaState(prev => ({ ...prev, speechActive: true, speechText: text }))
    const hideVisual = () => {
      if (currentId === speechIdRef.current) setLunaState(prev => ({ ...prev, speechActive: false, speechText: '' }))
    }

    if (volume > 0 && text && synth && typeof SpeechSynthesisUtterance !== 'undefined') {
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.volume = volume
      utterance.rate = 1.0
      utterance.pitch = 0.9
      utterance.onstart = showVisual
      utterance.onend = hideVisual
      utterance.onerror = hideVisual
      synth.speak(utterance)
      speechTimerRef.current = setTimeout(showVisual, 100) // visual fallback when voices are unavailable
    }
  }, [])

  const generateHelpText = useCallback(() => `Hello! I'm Luna, your virtual companion. I can:
    • Follow you around the home or stay where I am.
    • Show your wardrobe items from WYA.
    • Tell you my status. Try "status" or "help".
    • I cannot navigate to rooms yet: pathfinding is not implemented.`, [])

  const setFollowing = useCallback(async (following: boolean): Promise<LunaCommandResult> => {
    const result = await commit(
      { isFollowing: following },
      following ? 'Luna is following you' : 'Luna is staying here',
      following ? 'Could not start following' : 'Could not ask Luna to stay',
    )
    speak(result.ok ? (following ? 'Now following you!' : 'Staying here. Waiting for your command.') : result.message)
    return result
  }, [commit, speak])

  const toggleFollowing = useCallback(() => setFollowing(!stateRef.current.isFollowing), [setFollowing])

  const setExpression = useCallback(async (expression: LunaExpression) => {
    const result = await commit({ currentExpression: expression }, `Luna expression: ${expression}`, 'Could not change Luna expression')
    if (!result.ok) speak(result.message)
    return result
  }, [commit, speak])

  const persistReport = useCallback(async (previous: LunaState, next: LunaState) => {
    try {
      await persist(next)
    } catch (e) {
      stateRef.current = previous
      setLunaState(previous)
      setFeedback(`Luna status could not be saved: ${describe(e)}`)
    }
  }, [persist])

  /** Battery comes from the in-world robot; it is not a separate fake source. */
  const reportBattery = useCallback((level: number) => {
    if (!Number.isFinite(level)) return
    const rounded = Math.max(0, Math.min(100, Math.round(level)))
    const previous = stateRef.current
    if (rounded === previous.battery) return
    const next = { ...previous, battery: rounded }
    stateRef.current = next
    setLunaState(next)
    void persistReport(previous, next)
  }, [persistReport])

  const reportZone = useCallback((zone: string) => {
    const normalized = zone.trim()
    const previous = stateRef.current
    if (!normalized || normalized === previous.zone) return
    const next = { ...previous, zone: normalized }
    stateRef.current = next
    setLunaState(next)
    void persistReport(previous, next)
  }, [persistReport])

  const executeCommand = useCallback(async (cmd: string): Promise<LunaCommandResult> => {
    const normalized = cmd.toLowerCase().trim()
    setBusy(true)
    setFeedback('')
    setLunaState(prev => ({ ...prev, interactionStatus: 'providing_help' }))
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current)

    let result: LunaCommandResult
    switch (normalized) {
      case 'follow':
      case 'follow me':
      case 'following':
        result = await setFollowing(true)
        break

      case 'stay':
      case 'stop':
      case 'stay here':
      case 'stop following':
        result = await setFollowing(false)
        break

      case 'come closer': {
        const current = stateRef.current
        const message = current.isFollowing
          ? `I'm already following you from my current position (${current.zone}).`
          : 'I cannot walk over to you: pathfinding is not implemented, so I have not moved.'
        setFeedback(message)
        speak(message)
        result = { ok: false, message }
        break
      }

      case 'open wardrobe':
      case 'open my wardrobe':
      case 'show wardrobe':
        try {
          const wardrobe = await api<{ items?: any[] }>('/api/wardrobe/browse', { method: 'POST' })
          const items = wardrobe?.items ?? []
          const message = items.length
            ? `Your top items: ${items.slice(0, 5).map(i => i?.name ?? 'an item').join(', ')}`
            : 'Your wardrobe is empty.'
          setFeedback(message)
          speak(message)
          result = { ok: true, message }
        } catch (e) {
          const message = `I cannot reach your wardrobe right now: ${describe(e)}`
          setFeedback(message)
          speak(message)
          result = { ok: false, message }
        }
        break

      case 'go to jewelry studio':
      case 'go to jewellery studio':
      case 'go to studio':
      case 'take me to studio': {
        const message = 'I cannot navigate to the studio: pathfinding is not implemented, so I have not moved.'
        setFeedback(message)
        speak(message)
        result = { ok: false, message }
        break
      }

      case 'what can you do':
      case 'what are you':
      case 'help': {
        const message = generateHelpText()
        setFeedback(message)
        speak(message)
        result = { ok: true, message }
        break
      }

      case 'status':
      case 'where are you': {
        const s = stateRef.current
        const message = `I'm ${s.isFollowing ? 'following you' : 'staying here'}. Zone: ${s.zone}. Battery: ${s.battery}%.`
        setFeedback(message)
        speak(message)
        result = { ok: true, message }
        break
      }

      default: {
        const message = 'I didn\'t quite catch that. Try "help" for the commands I support.'
        setFeedback(message)
        speak(message)
        result = { ok: false, message }
      }
    }

    statusTimerRef.current = setTimeout(() => {
      setLunaState(prev => ({ ...prev, interactionStatus: 'idle' }))
    }, 3000)
    setBusy(false)
    return result
  }, [generateHelpText, setFollowing, speak])

  useEffect(() => {
    const handler = (e: Event) => {
      const text = (e as CustomEvent).detail?.text as string | undefined
      if (text) void executeCommand(text)
    }
    window.addEventListener('luna-command', handler)
    return () => window.removeEventListener('luna-command', handler)
  }, [executeCommand])

  return {
    lunaState,
    setLunaState,
    feedback,
    busy,
    speak,
    executeCommand,
    setFollowing,
    toggleFollowing,
    setExpression,
    reportBattery,
    reportZone,
  }
}
