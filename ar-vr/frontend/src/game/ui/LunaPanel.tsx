import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../lib/api'
import {
  askLuna, deleteLunaMemory, dismissLunaProactive, getLunaCapabilities, getLunaHistory,
  getLunaMemoryOptOut, getLunaProactive, listLunaMemory, setLunaMemoryOptOut,
  type LunaHistoryMessage, type LunaMemory, type LunaProactiveSuggestion,
} from '../../lib/lunaChat'
import { LUNA_THEME_PRESETS, type LunaAccessory, type LunaTheme } from '../../lib/luna'
import { parseLunaPlan, type LunaCommandIntent } from '../../lib/lunaCommands'
import { DESTINATIONS } from '../../lib/worldDestinations'
import { speakLuna, type LunaVoiceSettings } from '../luna/lunaVoice'

/**
 * Luna drawer (Pack 8): conversation wired to the gateway Luna layers
 * (context aggregation, memory, proactive suggestions, tools), a bond
 * level earned through conversation that unlocks Luna's upgrades
 * (accessories, drone mode), dress-Luna themes, viewable/deletable memory
 * with opt-out, optional speech input, and navigation commands.
 * Text is always primary; voice output follows the Settings bus.
 */

export interface LunaAppearanceState {
  shellColor: string
  eyeColor: string
  accentColor: string
  accessory: LunaAccessory
  theme: LunaTheme
}

/** Bond 1..5 from user conversation turns (one step per 4 turns, no guilt decay). */
export function bondLevelForTurns(userTurns: number): number {
  const turns = Number.isFinite(userTurns) ? Math.max(0, Math.floor(userTurns)) : 0
  return Math.min(5, 1 + Math.floor(turns / 4))
}

const ACCESSORY_UNLOCKS: { id: LunaAccessory; label: string; bond: number }[] = [
  { id: 'none', label: 'Plain', bond: 1 },
  { id: 'antenna', label: 'Antenna', bond: 1 },
  { id: 'visor', label: 'Visor', bond: 2 },
  { id: 'halo', label: 'Halo', bond: 3 },
]

const NAV_ALIASES: Record<string, string> = {
  shop: 'lane-boutique', boutique: 'lane-boutique', mall: 'lane-boutique',
  café: 'lane-cafe', cafe: 'lane-cafe',
  studio: 'neighbour-studio', home: 'home', mirror: 'home-mirror',
}

const PLAN_STEP_PHRASES: Partial<Record<LunaCommandIntent, string>> = {
  interact: 'greet whoever is there',
  follow: 'follow you',
  stay: 'wait where you leave me',
  closer: 'come closer',
  wardrobe: 'open your wardrobe when we arrive',
  come_home: 'head home',
  go_shopping: 'browse the shops',
  find_match: 'find a match for your look',
  studio: 'head to the studio',
  briefing: 'brief you on the way',
}

/** Parse "take me to the café" style commands into a location id. */
export function parseNavigateCommand(text: string): string | null {
  const match = text.toLowerCase().match(/take me to (?:the )?([a-zé ]+?)(?:[.!?,]|$)/)
  if (!match) return null
  const target = match[1].trim()
  for (const [alias, id] of Object.entries(NAV_ALIASES)) {
    if (target.includes(alias)) return id
  }
  return null
}

interface CompanionRow {
  name: string
  shell_color: string
  eye_color: string
  accent_color: string
  theme: LunaTheme
  accessory: LunaAccessory
}

export function LunaPanel({ lunaVoice, onSay, onNavigate, onAppearanceChange }: {
  lunaVoice?: LunaVoiceSettings
  onSay?: (line: string) => void
  onNavigate?: (locationId: string) => string
  onAppearanceChange?: (appearance: LunaAppearanceState & { drone: boolean }) => void
}) {
  const [messages, setMessages] = useState<LunaHistoryMessage[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [modeLabel, setModeLabel] = useState('')
  const [error, setError] = useState('')
  const [memories, setMemories] = useState<LunaMemory[]>([])
  const [memoryEnabled, setMemoryEnabled] = useState(true)
  const [suggestions, setSuggestions] = useState<LunaProactiveSuggestion[]>([])
  const [companion, setCompanion] = useState<CompanionRow | null>(null)
  const [briefing, setBriefing] = useState('')
  const [listening, setListening] = useState(false)
  const recognitionRef = useRef<{ stop: () => void } | null>(null)

  const userTurns = messages.filter(m => m.role === 'user').length
  const bond = bondLevelForTurns(userTurns)
  const drone = bond >= 4

  const loadMemory = useCallback(() => {
    listLunaMemory({ limit: 20 })
      .then(list => setMemories(list.memories ?? []))
      .catch(() => undefined)
    getLunaMemoryOptOut()
      .then(state => setMemoryEnabled(state.memory_enabled))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    getLunaCapabilities()
      .then(caps => setModeLabel(caps.mode === 'live' ? `Live · ${caps.provider}` : 'Mock mode — local replies, nothing leaves the gateway'))
      .catch(() => setModeLabel('Conversation service unavailable — messages will fail honestly below'))
    getLunaHistory()
      .then(history => setMessages(history.messages ?? []))
      .catch(() => undefined)
    api<CompanionRow>('/api/luna/companion')
      .then(setCompanion)
      .catch(() => undefined)
    getLunaProactive()
      .then(response => setSuggestions(response.suggestions ?? []))
      .catch(() => undefined)
    loadMemory()
  }, [loadMemory])

  const applyAppearance = async (patch: Partial<CompanionRow>) => {
    try {
      const saved = await api<CompanionRow>('/api/luna/companion', {
        method: 'PUT',
        body: JSON.stringify(patch),
      })
      setCompanion(saved)
      onAppearanceChange?.({
        shellColor: saved.shell_color,
        eyeColor: saved.eye_color,
        accentColor: saved.accent_color,
        accessory: saved.accessory,
        theme: saved.theme,
        drone,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Luna’s look could not be saved.')
    }
  }

  const send = async (raw: string) => {
    const text = raw.trim()
    if (!text || busy) return
    setError('')
    setMessages(prev => [...prev, { role: 'user', text }])
    setInput('')

    // Multi-step errands first: execute the (resolved) navigation step for
    // real and narrate the remaining steps in order, instead of losing the
    // whole request to a single-verb reply.
    const plan = parseLunaPlan(text, DESTINATIONS)
    const navStep = plan.find(step => step.intent === 'navigate' && step.destinationId)
    if (navStep?.destinationId && onNavigate) {
      const guidance = onNavigate(navStep.destinationId)
      const rest = plan
        .filter(step => step !== navStep)
        .map(step => PLAN_STEP_PHRASES[step.intent] ?? `deal with “${step.raw}”`)
      const reply = rest.length ? `${guidance} Then ${rest.join(', then ')}.` : guidance
      setMessages(prev => [...prev, { role: 'assistant', text: reply }])
      onSay?.(`Luna: “${reply}”`)
      return
    }

    const navTarget = parseNavigateCommand(text)
    if (navTarget && onNavigate) {
      const guidance = onNavigate(navTarget)
      setMessages(prev => [...prev, { role: 'assistant', text: guidance }])
      onSay?.(`Luna: “${guidance}”`)
      return
    }

    setBusy(true)
    try {
      const response = await askLuna(text)
      if ((response as { source?: string }).source === 'local-deterministic') {
        setModeLabel('Local replies — live Luna is unavailable right now')
      }
      setMessages(prev => [...prev, { role: 'assistant', text: response.reply }])
      if (lunaVoice) speakLuna(response.reply, lunaVoice)
      onSay?.(`Luna: “${response.reply}”`)
      loadMemory()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Luna could not be reached — try again in a moment.')
    } finally {
      setBusy(false)
    }
  }

  const startListening = () => {
    const win = globalThis as unknown as {
      SpeechRecognition?: new () => {
        lang: string
        onresult: ((event: { results: { [index: number]: { 0: { transcript: string } } } }) => void) | null
        onerror: (() => void) | null
        onend: (() => void) | null
        start: () => void
        stop: () => void
      }
      webkitSpeechRecognition?: new () => never
    }
    const Ctor = win.SpeechRecognition ?? win.webkitSpeechRecognition
    if (!Ctor) return
    const rec = new Ctor() as unknown as {
      lang: string
      onresult: ((event: { results: { [index: number]: { 0: { transcript: string } } } }) => void) | null
      onerror: (() => void) | null
      onend: (() => void) | null
      start: () => void
      stop: () => void
    }
    rec.lang = 'en'
    rec.onresult = event => {
      const transcript = event.results[0]?.[0]?.transcript ?? ''
      setListening(false)
      if (transcript) void send(transcript)
    }
    rec.onerror = () => setListening(false)
    rec.onend = () => setListening(false)
    recognitionRef.current = rec
    setListening(true)
    rec.start()
  }

  const loadBriefing = async () => {
    try {
      const data = await api<Record<string, unknown>>('/api/luna/briefing')
      const text = String(data.body ?? data.text ?? data.summary ?? data.briefing ?? '')
      setBriefing(text || 'Luna has gathered your day: check Missions for the next chapter and the Lane for weather.')
    } catch {
      setBriefing('The briefing could not be loaded right now — your missions and Codex are up to date on the other drawers.')
    }
  }

  const speechSupported = typeof globalThis !== 'undefined'
    && ('SpeechRecognition' in globalThis || 'webkitSpeechRecognition' in globalThis)

  return (
    <div className="ory-luna-panel">
      <p className="ory-note" role="status">
        Bond level {bond}/5 — grows with conversation, never decays, no guilt
        {drone ? ' · drone mode unlocked (she flies a little higher now)' : ''}
        {modeLabel ? ` · ${modeLabel}` : ''}
      </p>

      <div className="ory-luna-chat" aria-label="Conversation with Luna">
        {messages.length === 0 && <p className="ory-note">Say hello — Luna knows your weather, your outfit history and your missions.</p>}
        {messages.slice(-14).map((message, index) => (
          <p key={`${index}-${message.role}`} className={`ory-luna-msg ory-luna-msg--${message.role}`}>
            <strong>{message.role === 'user' ? 'You' : 'Luna'}:</strong> {message.text}
          </p>
        ))}
      </div>
      {error && <p className="ory-error" role="alert">{error}</p>}
      <form
        className="ory-luna-input"
        onSubmit={event => { event.preventDefault(); void send(input) }}
      >
        <input
          value={input}
          onChange={event => setInput(event.target.value)}
          placeholder="Talk to Luna — try “take me to the café”"
          aria-label="Message Luna"
        />
        <button type="submit" className="ory-btn ory-btn--primary" disabled={busy || !input.trim()}>
          {busy ? '…' : 'Send'}
        </button>
        {speechSupported && (
          <button
            type="button"
            className="ory-btn ory-btn--ghost"
            onClick={() => { if (listening) recognitionRef.current?.stop(); else startListening() }}
            aria-label={listening ? 'Stop listening' : 'Speak to Luna'}
          >
            {listening ? 'Listening…' : '🎤 Speak'}
          </button>
        )}
      </form>
      {!speechSupported && <p className="ory-note">Speech input is not available in this browser — typing works exactly the same.</p>}

      <h3 className="ory-mission-season">Today's briefing</h3>
      <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void loadBriefing()}>Ask Luna for today's briefing</button>
      {briefing && <p className="ory-note" role="status">{briefing}</p>}

      {suggestions.length > 0 && (
        <>
          <h3 className="ory-mission-season">Luna suggests</h3>
          {suggestions.map(suggestion => (
            <div key={suggestion.category} className="ory-codex-item ory-codex-item--unlocked">
              <div>
                <strong>{suggestion.title}</strong>
                <p>{suggestion.body}</p>
              </div>
              <button
                type="button" className="ory-btn ory-btn--ghost"
                onClick={() => {
                  dismissLunaProactive(suggestion.category).catch(() => undefined)
                  setSuggestions(prev => prev.filter(s => s.category !== suggestion.category))
                }}
              >
                Dismiss
              </button>
            </div>
          ))}
        </>
      )}

      <h3 className="ory-mission-season">Dress Luna</h3>
      <p className="ory-note">Themes recolour her shell, eyes and accent. Accessories unlock as your bond grows — neighbours notice when she flies by.</p>
      <div className="ory-chip-row" aria-label="Luna themes">
        {(Object.keys(LUNA_THEME_PRESETS) as LunaTheme[]).map(theme => (
          <button
            key={theme} type="button"
            className={companion?.theme === theme ? 'active' : ''}
            onClick={() => void applyAppearance({
              theme,
              shell_color: LUNA_THEME_PRESETS[theme].shellColor,
              eye_color: LUNA_THEME_PRESETS[theme].eyeColor,
              accent_color: LUNA_THEME_PRESETS[theme].accentColor,
            })}
          >
            {LUNA_THEME_PRESETS[theme].label}
          </button>
        ))}
      </div>
      <div className="ory-chip-row" aria-label="Luna accessories">
        {ACCESSORY_UNLOCKS.map(item => (
          <button
            key={item.id} type="button"
            className={companion?.accessory === item.id ? 'active' : ''}
            disabled={bond < item.bond}
            title={bond < item.bond ? `Unlocks at bond ${item.bond}` : item.label}
            onClick={() => void applyAppearance({ accessory: item.id })}
          >
            {item.label}{bond < item.bond ? ` 🔒${item.bond}` : ''}
          </button>
        ))}
      </div>

      <h3 className="ory-mission-season">Luna's memory</h3>
      <label className="ory-sound-toggle">
        <input
          type="checkbox"
          checked={memoryEnabled}
          onChange={event => {
            const next = event.target.checked
            setMemoryEnabled(next)
            setLunaMemoryOptOut(next).catch(() => setMemoryEnabled(!next))
            if (!next) setMemories([])
          }}
        />
        <span>Let Luna remember our conversations</span>
      </label>
      {memoryEnabled && memories.length === 0 && <p className="ory-note">No memories yet — Luna writes down what matters as you talk.</p>}
      {memoryEnabled && memories.map(memory => (
        <div key={memory.memory_id} className="ory-codex-item">
          <div>
            <strong>{memory.category}</strong>
            <p>{memory.content}</p>
          </div>
          <button
            type="button" className="ory-btn ory-btn--ghost"
            onClick={() => {
              deleteLunaMemory(memory.memory_id)
                .then(() => setMemories(prev => prev.filter(m => m.memory_id !== memory.memory_id)))
                .catch(() => setError('That memory could not be deleted right now.'))
            }}
          >
            Delete
          </button>
        </div>
      ))}
      <p className="ory-note">Memory is yours: view it here, delete any of it, or turn it off entirely. Turning it off stops new memories.</p>
    </div>
  )
}

