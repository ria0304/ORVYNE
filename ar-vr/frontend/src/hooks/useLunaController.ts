import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import type { LunaExpression } from '../lib/environment'
import type { LunaState } from '../lib/luna'
import { DESTINATIONS } from '../lib/worldDestinations'
import { isRememberRequest, parseCompoundFollowUp, parseLunaCommand, parseLunaNavigation, parseRememberCommand } from '../lib/lunaCommands'
import { isReminderRequest, parseReminderCommand } from '../lib/lunaReminders'
import { askLuna, executeLunaTool, getLunaMemoryOptOut, lunaSourceLabel } from '../lib/lunaChat'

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
  zone: '',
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
const clampBattery = (value: number) => Math.max(0, Math.min(100, Math.round(value)))

/**
 * The only owner of Luna's state. Commands write through to the authenticated
 * backend and roll back locally when the write fails, so the HUD never claims
 * a command succeeded when it did not.
 */
export interface LunaControllerActions {
  onComeHome?: () => Promise<LunaCommandResult> | LunaCommandResult
  onGoShopping?: () => Promise<LunaCommandResult> | LunaCommandResult
  onFindMatch?: () => Promise<LunaCommandResult> | LunaCommandResult
  /** Bring the in-world robot closer to the player. Omitted where no 3D world is mounted. */
  onComeCloser?: () => Promise<LunaCommandResult> | LunaCommandResult
  /** Open the World Creation Studio. Omitted where routing is not available. */
  onOpenStudio?: () => Promise<LunaCommandResult> | LunaCommandResult
  /** Persist a parsed "remind me" request. Omitted where reminders are not available. */
  onCreateReminder?: (text: string, dueAt: Date) => Promise<LunaCommandResult> | LunaCommandResult
  /** Build a cross-system daily briefing. Omitted where the gateway is not mounted. */
  onBriefing?: () => Promise<LunaCommandResult> | LunaCommandResult
  /** Guide the player to a catalogue destination by id. Omitted outside the 3D world. */
  onNavigate?: (destinationId: string, label: string) => Promise<LunaCommandResult> | LunaCommandResult
  /** Use/open/greet in the world; receives the player's words for targeting. */
  onInteract?: (text: string) => Promise<LunaCommandResult> | LunaCommandResult
}

/**
 * Navigate the user to their personal home via the gateway API.
 * Resets the player state to the starter home position.
 */
async function defaultOnComeHome(): Promise<LunaCommandResult> {
  const result = await api<{ success: boolean; user_id: string; position: any; room_id: string }>('/api/luna/come_home', { method: 'POST' })
  if (result.success) {
    return { ok: true, message: 'Heading home.' }
  }
  return { ok: false, message: 'Could not navigate home.' }
}

export function useLunaController(actions: LunaControllerActions = {}) {
  const actionsRef = useRef(actions)
  actionsRef.current = actions
  const speechSynthRef = useRef<SpeechSynthesis | null>(null)
  const [lunaState, setLunaState] = useState<LunaState>(INITIAL)
  const [feedback, setFeedback] = useState('')
  const [busy, setBusy] = useState(false)
  const stateRef = useRef<LunaState>(INITIAL)
  const busyRef = useRef(false)
  const speechTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const speechIdRef = useRef(0)
  const statusTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const commandIdRef = useRef(0)
  const pendingMemoryRef = useRef<{ token: string; content: string } | null>(null)

  const persist = useCallback(async (next: LunaState) => {
    await api('/api/luna/state/set_state', { method: 'POST', body: JSON.stringify(backendPayload(next)) })
  }, [])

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
          battery: typeof data.battery === 'number' ? clampBattery(data.battery) : stateRef.current.battery,
          zone: typeof data.zone === 'string' ? data.zone : '',
          interactionStatus: 'idle',
          speechActive: false,
          speechText: '',
        }
        stateRef.current = next
        setLunaState(next)
        void persist(next).catch(() => undefined)
      })
      .catch(() => {
        if (alive) setFeedback('Luna status unavailable; showing local defaults.')
      })
    return () => { alive = false }
  }, [persist])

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

  const setSpeechVisual = useCallback((active: boolean, text = '') => {
    const previous = stateRef.current
    if (previous.speechActive === active && previous.speechText === text) return
    const next = { ...previous, speechActive: active, speechText: text }
    stateRef.current = next
    setLunaState(next)
  }, [])

  const speak = useCallback((text: string) => {
    const synth = typeof window !== 'undefined' ? window.speechSynthesis : null
    speechSynthRef.current = synth
    const volume = stateRef.current.voiceMuted ? 0 : stateRef.current.voiceVolume

    speechIdRef.current++
    if (speechTimerRef.current) clearTimeout(speechTimerRef.current)
    synth?.cancel()
    setSpeechVisual(false, '')

    if (!text || volume <= 0 || !synth || typeof SpeechSynthesisUtterance === 'undefined') return

    const currentId = speechIdRef.current
    setSpeechVisual(true, text)
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.volume = volume
    utterance.rate = 1.0
    utterance.pitch = 0.9
    const hideVisual = () => {
      if (currentId === speechIdRef.current) setSpeechVisual(false, '')
    }
    utterance.onend = hideVisual
    utterance.onerror = hideVisual
    synth.speak(utterance)
    const durationMs = Math.min(12000, Math.max(2500, text.length * 60))
    speechTimerRef.current = setTimeout(hideVisual, durationMs)
  }, [setSpeechVisual])

  const generateHelpText = useCallback(() => `Hello! I'm Luna, your virtual companion. I can:
    • Follow you around the home or stay where I am.
    • Show your wardrobe items from WYA.
    • Take you home ("come home"), head to shops ("go shopping"), or suggest an outfit match ("find a match").
    • Guide you to a place ("take me to the museum") or use what is in reach ("interact", "say hello").
    • Remember a preference when you ask ("remember that I love quiet galleries") — I ask you to confirm before saving.
    • Answer other questions through the configured Luna chat provider.
    • Tell you my status. Try "status" or "help".`, [])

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
    const previous = stateRef.current
    const next = { ...previous, currentExpression: expression }
    stateRef.current = next
    setLunaState(next)
    try {
      await persist(next)
      return { ok: true, message: `Luna expression: ${expression}` }
    } catch (e) {
      stateRef.current = previous
      setLunaState(previous)
      const message = `Could not change Luna expression: ${describe(e)}`
      speak(message)
      return { ok: false, message }
    }
  }, [persist, speak])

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
    const rounded = clampBattery(level)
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
    if (normalized === previous.zone) return
    const next = { ...previous, zone: normalized }
    stateRef.current = next
    setLunaState(next)
    void persistReport(previous, next)
  }, [persistReport])

  const executeCommand = useCallback(async (cmd: string): Promise<LunaCommandResult> => {
    if (busyRef.current) {
      const message = 'Luna is still working on the previous command.'
      setFeedback(message)
      return { ok: false, message }
    }
    const commandId = ++commandIdRef.current
    busyRef.current = true
    setBusy(true)
    setFeedback('')
    if (statusTimerRef.current) clearTimeout(statusTimerRef.current)
    const working = { ...stateRef.current, interactionStatus: 'providing_help' as const }
    stateRef.current = working
    setLunaState(working)

    let result: LunaCommandResult = { ok: false, message: 'Luna could not finish that command.' }
    try {
      switch (parseLunaCommand(cmd)) {
        case 'follow':
          result = await setFollowing(true)
          break

        case 'stay':
          result = await setFollowing(false)
          break

        case 'closer': {
          const onComeCloser = actionsRef.current.onComeCloser
          if (!onComeCloser) {
            const message = 'I cannot walk over to you here. Open the world view and call me again.'
            setFeedback(message)
            speak(message)
            result = { ok: false, message }
            break
          }
          const r = await onComeCloser()
          const message = r.message || (r.ok ? 'Coming over to you.' : 'I could not get to you.')
          setFeedback(message)
          speak(message)
          result = { ok: r.ok, message }
          break
        }

        case 'wardrobe':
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

        case 'studio': {
          const onOpenStudio = actionsRef.current.onOpenStudio
          if (!onOpenStudio) {
            const message = 'I cannot open the studio from here. Open the world view and ask me again.'
            setFeedback(message)
            speak(message)
            result = { ok: false, message }
            break
          }
          const r = await onOpenStudio()
          const message = r.message || (r.ok ? 'Opening the Studio.' : 'I could not open the Studio.')
          setFeedback(message)
          speak(message)
          result = { ok: r.ok, message }
          break
        }

        case 'help': {
          const message = generateHelpText()
          setFeedback(message)
          speak(message)
          result = { ok: true, message }
          break
        }

        case 'status': {
          const s = stateRef.current
          const message = `I'm ${s.isFollowing ? 'following you' : 'staying here'}. Zone: ${s.zone || 'unknown'}. Battery: ${s.battery}%.`
          setFeedback(message)
          speak(message)
          result = { ok: true, message }
          break
        }

        case 'come_home': {
          const onComeHome = actionsRef.current.onComeHome || defaultOnComeHome
          const r = await onComeHome()
          const message = r.message || (r.ok ? 'Heading home.' : 'I could not take you home.')
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        case 'go_shopping': {
          if (!actionsRef.current.onGoShopping) {
            const message = 'Shopping navigation is not available right now.'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const r = await actionsRef.current.onGoShopping()
          const message = r.message || (r.ok ? 'Heading to the shops.' : 'I could not take you shopping.')
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        case 'find_match': {
          if (!actionsRef.current.onFindMatch) {
            const message = 'I can help match outfits from WYA once wardrobe context is available.'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const r = await actionsRef.current.onFindMatch()
          const message = r.message || (r.ok ? 'I found a match.' : 'I could not find a match.')
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        case 'navigate': {
          const target = parseLunaNavigation(cmd, DESTINATIONS)
          if (!target) {
            const message = 'I could not find that place. Try a destination like the museum, the beach or the mall.'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const onNavigate = actionsRef.current.onNavigate
          if (!onNavigate) {
            const message = `I can guide you to ${target.label} once the world view is open.`
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const r = await onNavigate(target.destinationId, target.label)
          let message = r.message || (r.ok ? `Heading to ${target.label}.` : `I could not route you to ${target.label}.`)
          // Two-step errand: "…then say hello" runs once the route is set.
          if (r.ok && parseCompoundFollowUp(cmd) === 'interact' && actionsRef.current.onInteract) {
            const follow = await actionsRef.current.onInteract(cmd)
            if (follow.ok) message = `${message} ${follow.message || 'Done — I interacted with what is in reach.'}`
            else message = `${message} ${follow.message || 'Nothing was within reach there.'}`
          }
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        case 'interact': {
          const onInteract = actionsRef.current.onInteract
          if (!onInteract) {
            const message = 'I can only use things around you once the world view is open.'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const r = await onInteract(cmd)
          const message = r.message || (r.ok ? 'Done — I used what is in reach.' : 'There was nothing within reach to use.')
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        case 'briefing': {
          const onBriefing = actionsRef.current.onBriefing
          if (!onBriefing) {
            const message = 'I cannot prepare a briefing here.'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const r = await onBriefing()
          const message = r.message || (r.ok ? 'Here is your briefing.' : 'I could not prepare your briefing.')
          setFeedback(message); speak(message); result = { ok: r.ok, message }; break
        }

        default: {
          const pendingMemory = pendingMemoryRef.current
          if (pendingMemory) {
            const answer = cmd.trim().toLowerCase().replace(/[!.,?]+$/, '').trim()
            if (/^(?:yes|yeah|yep|yup|sure|ok|okay|confirm|save(?: it)?|please save(?: it)?|do it)$/.test(answer)) {
              pendingMemoryRef.current = null
              try {
                const confirmed = await executeLunaTool('set_memory', {}, pendingMemory.token)
                const data = (confirmed.data && typeof confirmed.data === 'object' ? confirmed.data : {}) as Record<string, unknown>
                const message = confirmed.ok && !confirmed.confirmation_required && typeof data.memory_id === 'string'
                  ? `Saved — I'll remember that.`
                  : `I couldn't save that memory: ${confirmed.error ?? 'the confirmation was not accepted.'}`
                setFeedback(message); speak(message); result = { ok: confirmed.ok && typeof data.memory_id === 'string', message }; break
              } catch (e) {
                const message = `I couldn't save that memory: ${describe(e)}`
                setFeedback(message); speak(message); result = { ok: false, message }; break
              }
            }
            if (/^(?:no|nope|cancel|never mind|don't save(?: it)?|do not save(?: it)?|drop it)$/.test(answer)) {
              pendingMemoryRef.current = null
              const message = "Okay — I won't save that."
              setFeedback(message); speak(message); result = { ok: true, message }; break
            }
            // Any other command abandons the staged prompt rather than leaving
            // a later unrelated "yes" able to save a stale memory.
            pendingMemoryRef.current = null
          }
          const memoryContent = parseRememberCommand(cmd)
          if (memoryContent) {
            try {
              const optOut = await getLunaMemoryOptOut()
              if (!optOut.memory_enabled) {
                const message = "Memory is turned off, so I won't save that. Turn memory back on in Luna settings if you want me to remember."
                setFeedback(message); speak(message); result = { ok: false, message }; break
              }
              const staged = await executeLunaTool('set_memory', {
                content: memoryContent,
                category: 'long_term',
                source: 'luna-command',
                approved: false,
              })
              if (staged.confirmation_required && staged.confirmation_token) {
                pendingMemoryRef.current = { token: staged.confirmation_token, content: memoryContent }
                const message = `I can remember that: "${memoryContent}". Say "yes" to save it, or "no" to drop it.`
                setFeedback(message); speak(message); result = { ok: true, message }; break
              }
              const data = (staged.data && typeof staged.data === 'object' ? staged.data : {}) as Record<string, unknown>
              if (staged.ok && typeof data.memory_id === 'string') {
                const message = `Saved — I'll remember that.`
                setFeedback(message); speak(message); result = { ok: true, message }; break
              }
              const message = `I couldn't save that memory: ${staged.error ?? 'the memory service did not accept it.'}`
              setFeedback(message); speak(message); result = { ok: false, message }; break
            } catch (e) {
              const message = `I couldn't save that memory: ${describe(e)}`
              setFeedback(message); speak(message); result = { ok: false, message }; break
            }
          }
          if (isRememberRequest(cmd)) {
            const message = 'Tell me what to remember, for example: "remember that I prefer quiet galleries."'
            setFeedback(message); speak(message); result = { ok: false, message }; break
          }
          const reminder = parseReminderCommand(cmd)
          if (reminder) {
            const onCreateReminder = actionsRef.current.onCreateReminder
            if (!onCreateReminder) {
              const message = 'I cannot save reminders here.'
              setFeedback(message)
              speak(message)
              result = { ok: false, message }
              break
            }
            const r = await onCreateReminder(reminder.text, reminder.dueAt)
            const message = r.message || (r.ok ? 'Reminder saved.' : 'I could not save that reminder.')
            setFeedback(message)
            speak(message)
            result = { ok: r.ok, message }
            break
          }
          if (isReminderRequest(cmd)) {
            const message = 'Tell me when, for example: "remind me to water the plants in 10 minutes" or "remind me at 18:30 to cook dinner".'
            setFeedback(message)
            speak(message)
            result = { ok: false, message }
            break
          }
          try {
            const chat = await askLuna(cmd.trim())
            const label = lunaSourceLabel(chat.mode, chat.source)
            const message = `[${label}] ${chat.reply || 'Luna had no reply.'}`
            setFeedback(message)
            speak(message)
            result = { ok: true, message }
          } catch (e) {
            const message = `Luna could not answer that right now: ${describe(e)}`
            setFeedback(message)
            speak(message)
            result = { ok: false, message }
          }
        }
      }
    } catch (e) {
      const message = `Luna command failed: ${describe(e)}`
      setFeedback(message)
      speak(message)
      result = { ok: false, message }
    } finally {
      if (commandId === commandIdRef.current) {
        statusTimerRef.current = setTimeout(() => {
          if (commandId !== commandIdRef.current) return
          const next = { ...stateRef.current, interactionStatus: 'idle' as const }
          stateRef.current = next
          setLunaState(next)
        }, 3000)
        busyRef.current = false
        setBusy(false)
      }
    }
    return result
  }, [generateHelpText, setFollowing, speak])

  useEffect(() => {
    const handler = (e: Event) => {
      const text = (e as CustomEvent).detail?.text as string | undefined
      if (text) void executeCommand(text)
    }
    window.addEventListener('luna-command', handler)
    return () => {
      window.removeEventListener('luna-command', handler)
      speechSynthRef.current?.cancel()
    }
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
