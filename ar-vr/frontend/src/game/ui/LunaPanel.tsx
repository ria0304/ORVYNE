import { useCallback, useEffect, useRef, useState } from 'react'
import type {
  LunaHistoryMessage, LunaMemory, LunaProactiveSuggestion, LunaToolResult,
} from '../../lib/lunaChat'
import { useGameRuntime } from '../runtime/useGameRuntime'
import { LUNA_THEME_PRESETS, type LunaAccessory, type LunaTheme } from '../../lib/luna'
import type { LunaCompanionRow } from '../runtime/gameGateway'
import { parseLunaCommand, parseLunaPlan, type LunaCommandIntent } from '../../lib/lunaCommands'
import {
  colourForPaint, matchByName, parseLunaGameAction, slotForCategory, type LunaGameAction,
} from '../../lib/lunaGameActions'
import type { DrawerId, Look } from '../state/types'
import { DESTINATIONS } from '../../lib/worldDestinations'
import { speakLuna, type LunaVoiceSettings } from '../luna/lunaVoice'
import { describeDue, isReminderRequest, parseReminderCommand } from '../../lib/lunaReminders'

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

/** Luna reminders list: created via Luna chat ("remind me to … in 10
 *  minutes") or the gateway API; completable here. Refreshes whenever the
 *  conversation grows (a chat-created reminder appears immediately). */
function RemindersSection({ refreshKey }: { refreshKey: number }) {
  const gw = useGameRuntime().gateway
  const [reminders, setReminders] = useState<Awaited<ReturnType<typeof gw.social.listReminders>>>([])
  const [error, setError] = useState('')

  const load = useCallback(() => {
    gw.social.listReminders()
      .then(setReminders)
      .catch(() => setError('Reminders could not be loaded right now.'))
  }, [gw])
  useEffect(load, [load, refreshKey])

  return (
    <section aria-label="Luna reminders">
      <h3 className="ory-mission-season">Reminders</h3>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {reminders.length === 0 && !error && (
        <p className="ory-note">No pending reminders — ask Luna to remind you of something.</p>
      )}
      <ul>
        {reminders.map(reminder => (
          <li key={reminder.reminder_id}>
            <span>{reminder.text}{reminder.due_at ? ` — due ${reminder.due_at}` : ''}</span>{' '}
            <button
              type="button"
              className="ory-btn ory-btn--ghost"
              onClick={() => void gw.social.completeReminder(reminder.reminder_id)
                .then(load)
                .catch(() => setError('That reminder could not be completed.'))}
            >
              Complete reminder {reminder.text}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function LunaPanel({ lunaVoice, onSay, onNavigate, onOpen, onAppearanceChange, onWorldChanged, look }: {
  lunaVoice?: LunaVoiceSettings
  onSay?: (line: string) => void
  onNavigate?: (locationId: string) => string
  onOpen?: (drawer: Exclude<DrawerId, null>) => void
  onAppearanceChange?: (appearance: LunaAppearanceState & { drone: boolean }) => void
  /** Reload the outfit/home/wallet after a confirmed world action. */
  onWorldChanged?: () => void | Promise<void>
  look?: Look | null
}) {
  const gw = useGameRuntime().gateway
  const [messages, setMessages] = useState<LunaHistoryMessage[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [modeLabel, setModeLabel] = useState('')
  const [error, setError] = useState('')
  const [memories, setMemories] = useState<LunaMemory[]>([])
  const [memoryEnabled, setMemoryEnabled] = useState(true)
  const [suggestions, setSuggestions] = useState<LunaProactiveSuggestion[]>([])
  const [companion, setCompanion] = useState<LunaCompanionRow | null>(null)
  const [briefing, setBriefing] = useState('')
  const [listening, setListening] = useState(false)
  const [pendingAction, setPendingAction] = useState<{
    tool: string
    args: Record<string, unknown>
    token: string
    prompt: string
    success: string
  } | null>(null)
  const recognitionRef = useRef<{ stop: () => void } | null>(null)

  const userTurns = messages.filter(m => m.role === 'user').length
  const bond = bondLevelForTurns(userTurns)
  const drone = bond >= 4

  const loadMemory = useCallback(() => {
    gw.luna.listMemory({ limit: 20 })
      .then(list => setMemories(list.memories ?? []))
      .catch(() => undefined)
    gw.luna.memoryOptOut()
      .then(state => setMemoryEnabled(state.memory_enabled))
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    gw.luna.capabilities()
      .then(caps => setModeLabel(caps.mode === 'live' ? `Live · ${caps.provider}` : 'Mock mode — local replies, nothing leaves the gateway'))
      .catch(() => setModeLabel('Conversation service unavailable — messages will fail honestly below'))
    gw.luna.history()
      .then(history => setMessages(history.messages ?? []))
      .catch(() => undefined)
    gw.luna.companion()
      .then(row => setCompanion(row))
      .catch(() => undefined)
    gw.luna.proactive()
      .then(response => setSuggestions(response.suggestions ?? []))
      .catch(() => undefined)
    loadMemory()
  }, [loadMemory])

  const applyAppearance = async (patch: Partial<LunaCompanionRow>) => {
    try {
      const saved = await gw.luna.saveCompanion(patch)
      setCompanion(saved)
      onAppearanceChange?.({
        shellColor: saved.shell_color,
        eyeColor: saved.eye_color,
        accentColor: saved.accent_color,
        accessory: saved.accessory as LunaAccessory,
        theme: saved.theme as LunaTheme,
        drone,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Luna’s look could not be saved.')
    }
  }

  const respond = (text: string) => {
    setMessages(prev => [...prev, { role: 'assistant', text }])
    if (lunaVoice) speakLuna(text, lunaVoice)
    onSay?.(`Luna: “${text}”`)
  }

  const confirmationSuccess = (tool: string): string => {
    if (tool === 'wear_outfit') return 'Wearing the look you chose. Your shared avatar is updated.'
    if (tool === 'place_furniture') return 'Placed the furniture in your home.'
    if (tool === 'style_home') return 'Updated your home’s paint, floor or lighting.'
    if (tool === 'buy_item') return 'Bought with ORVYNE credits — it is in your inventory.'
    if (tool === 'set_memory') return 'I will remember that.'
    return 'Done.'
  }

  const stageResult = (tool: string, args: Record<string, unknown>, result: LunaToolResult, success: string) => {
    if (result.confirmation_required && result.confirmation_token) {
      const prompt = result.confirmation_prompt || 'Confirm this action?'
      setPendingAction({ tool, args, token: result.confirmation_token, prompt, success })
      respond(prompt)
      return true
    }
    if (!result.ok) {
      setError(result.error || `${tool} could not be completed.`)
      return true
    }
    respond(success)
    void onWorldChanged?.()
    return true
  }

  const runAction = async (action: LunaGameAction) => {
    setBusy(true)
    setError('')
    try {
      if (action.kind === 'wear') {
        const wardrobe = await gw.luna.executeTool('get_wardrobe', {})
        const garments = Array.isArray((wardrobe.data as { garments?: unknown })?.garments)
          ? ((wardrobe.data as { garments: Record<string, unknown>[] }).garments)
          : []
        const match = matchByName(garments, action.query)
        if (!match) {
          respond(`I couldn't find “${action.query}” in your wardrobe. Try “open my wardrobe” so we can pick together.`)
          return
        }
        const slot = String(match.slot || slotForCategory(String(match.category ?? '')) || '')
        if (!slotForCategory(String(match.category ?? '')) && !slot) {
          respond(`I found ${String(match.name ?? 'that piece')}, but it isn't a wearable avatar slot yet.`)
          return
        }
        const current = (look?.items ?? []).filter(item => item.slot !== slot)
        const items = [...current, { ...match, slot, category: String(match.category ?? slot), source: String(match.source ?? 'wya') }]
        const result = await gw.luna.executeTool('wear_outfit', { items })
        stageResult('wear_outfit', { items }, result, `Wearing ${String(match.name ?? action.query)}. Your shared avatar is updated.`)
        return
      }
      if (action.kind === 'buy') {
        const shop = await gw.luna.executeTool('get_shop', {})
        const products = Array.isArray((shop.data as { products?: unknown })?.products)
          ? ((shop.data as { products: Record<string, unknown>[] }).products)
          : []
        const match = matchByName(products, action.query)
        if (!match) {
          respond(`I couldn't find “${action.query}” in the mall catalogue. I won't invent a purchase.`)
          return
        }
        const args = { product_id: String(match.product_id), qty: action.qty }
        const result = await gw.luna.executeTool('buy_item', args)
        stageResult('buy_item', args, result, `Bought ${action.qty} × ${String(match.name)} with ORVYNE credits. It's in your inventory.`)
        return
      }
      if (action.kind === 'place') {
        const home = await gw.luna.executeTool('get_home', {})
        const rooms = Array.isArray((home.data as { furniture?: unknown; room_functions?: unknown })?.furniture)
          ? ((home.data as { furniture: Record<string, unknown>[] }).furniture)
          : []
        void rooms
        const functions = ((home.data as { room_functions?: Record<string, string> })?.room_functions ?? {})
        const roomId = Object.keys(functions).find(id => action.room?.includes(id) || id.includes((action.room ?? '').split(' ')[0]))
          ?? Object.keys(functions)[0]
        if (!roomId) {
          respond('I could not read your room plan, so I did not place anything.')
          return
        }
        const args = {
          items: [{
            kind: action.furnitureKind,
            room_id: roomId,
            x: 5,
            z: 4,
            rotation: 0,
            color: '#8f6448',
          }],
        }
        const result = await gw.luna.executeTool('place_furniture', args)
        stageResult('place_furniture', args, result, `Placed a ${action.furnitureKind} in ${roomId.replace(/-/g, ' ')}.`)
        return
      }
      if (action.kind === 'paint') {
        const colour = colourForPaint(action.query)
        if (!colour) {
          respond(`I don't have “${action.query}” as a home colour. Name a colour like sage, burgundy or cream.`)
          return
        }
        const home = await gw.luna.executeTool('get_home', {})
        const rooms = ((home.data as { room_functions?: Record<string, string> })?.room_functions ?? {})
        const wall_colors = Object.fromEntries(Object.keys(rooms).map(id => [id, colour]))
        const args = { wall_colors }
        const result = await gw.luna.executeTool('style_home', args)
        stageResult('style_home', args, result, `Painted the rooms ${action.query}. The harmony preview will update with the build.`)
        return
      }
      if (action.kind === 'lighting') {
        const args = { lighting: action.query }
        const result = await gw.luna.executeTool('style_home', args)
        stageResult('style_home', args, result, `Set the home lighting to ${action.query}.`)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Luna could not complete that action.')
    } finally {
      setBusy(false)
    }
  }

  const runCommandTool = async (intent: LunaCommandIntent) => {
    setBusy(true)
    setError('')
    try {
      if (intent === 'wardrobe') {
        const result = await gw.luna.executeTool('get_wardrobe', {})
        if (!result.ok) {
          respond(result.error || 'Your wardrobe is unavailable right now.')
          return
        }
        const garments = ((result.data as { garments?: unknown[] })?.garments ?? []) as unknown[]
        const outfits = ((result.data as { saved_outfits?: unknown[] })?.saved_outfits ?? []) as unknown[]
        respond(`Your wardrobe has ${garments.length} garment${garments.length === 1 ? '' : 's'} and ${outfits.length} saved outfit${outfits.length === 1 ? '' : 's'}. I've opened it so we can choose.`)
        onOpen?.('wardrobe')
        return
      }
      if (intent === 'find_match') {
        const [looks, wardrobe] = await Promise.all([
          gw.luna.executeTool('get_looks', {}), gw.luna.executeTool('get_wardrobe', {}),
        ])
        if (!looks.ok || !wardrobe.ok) {
          respond(looks.error || wardrobe.error || 'I cannot reach your looks and wardrobe right now — try again in a moment.')
          return
        }
        const saved = ((looks.data as { looks?: unknown[] })?.looks ?? []) as { name?: string }[]
        const garments = ((wardrobe.data as { garments?: unknown[] })?.garments ?? []) as { name?: string }[]
        const named = saved.map(entry => entry.name).filter(Boolean).slice(0, 3)
        const piece = garments.map(entry => entry.name).filter(Boolean).slice(0, 2)
        respond(named.length
          ? `Your saved looks (${named.join(', ')}) are the safest match. I've opened the mirror.`
          : piece.length
            ? `Try ${piece.join(' with ')} — I've opened the mirror to test it.`
            : 'No saved wardrobe pieces are available yet. I can open the wardrobe so we can build a look.')
        onOpen?.('mirror')
        return
      }
      if (intent === 'go_shopping') {
        const result = await gw.luna.executeTool('get_shop', {})
        if (!result.ok) {
          respond(result.error || 'The shop catalogue is unavailable right now.')
          return
        }
        const products = ((result.data as { products?: unknown[] })?.products ?? []) as { name?: string; price?: number }[]
        const wallet = (result.data as { wallet?: { credits?: number; currency?: string } })?.wallet
        const picks = products.slice(0, 3).map(product => `${product.name} (${product.price} ORV)`)
        respond(`You have ${wallet?.credits ?? 'some'} ${wallet?.currency ?? 'ORV'}. ${picks.length ? `Today's picks: ${picks.join(', ')}.` : 'The catalogue is empty right now.'} I've opened the shop.`)
        onOpen?.('shop')
        return
      }
      if (intent === 'briefing') {
        const result = await gw.luna.executeTool('get_daily_briefing', {})
        const data = result.data as { greeting?: string; headline?: string; sections?: { title: string; count: number }[] } | undefined
        if (result.ok && data) {
          const active = (data.sections ?? []).filter(section => section.count > 0)
          const extra = active.length ? ` ${active.map(section => `${section.title}: ${section.count}`).join(' · ')}.` : ''
          respond(`${data.greeting ?? 'Here is your day.'} ${data.headline ?? ''}${extra}`.trim())
          return
        }
        respond(result.error || 'I could not gather your briefing right now — try again in a moment.')
        return
      }
    } catch (err) {
      respond(err instanceof Error ? err.message : 'Luna could not reach that service.')
    } finally {
      setBusy(false)
    }
  }

  const send = async (raw: string) => {
    const text = raw.trim()
    if (!text || busy) return
    setError('')
    setMessages(prev => [...prev, { role: 'user', text }])
    setInput('')

    const gameAction = parseLunaGameAction(text)
    if (gameAction) {
      await runAction(gameAction)
      return
    }

    // Reminder requests are handled locally (deterministic parsing in
    // lib/lunaReminders): with a usable time we create the reminder via the
    // gateway; without one we say so honestly and create nothing. This runs
    // before the provider call so it works in mock mode and with WYA down.
    if (isReminderRequest(text)) {
      const parsed = parseReminderCommand(text)
      if (!parsed) {
        setMessages(prev => [...prev, { role: 'assistant', text: 'Tell me when — for example, "remind me to stretch in 10 minutes".' }])
        return
      }
      try {
        await gw.social.createReminder(parsed.text, parsed.dueAt.toISOString())
        setMessages(prev => [...prev, { role: 'assistant', text: `I'll remind you to ${parsed.text} — ${describeDue(parsed.dueAt)}.` }])
      } catch {
        setError('That reminder could not be saved right now.')
      }
      return
    }

    const commandIntent = parseLunaCommand(text)
    if (['wardrobe', 'find_match', 'go_shopping', 'briefing'].includes(commandIntent)) {
      await runCommandTool(commandIntent)
      return
    }
    // Companion/presence commands are answered locally (no provider call):
    // follow/stay/closer steer Luna's drone behaviour conversationally,
    // come_home/studio reuse the same guidance navigation as "take me to…".
    if (['follow', 'stay', 'closer', 'come_home', 'studio', 'help', 'status'].includes(commandIntent)) {
      if (commandIntent === 'come_home' && onNavigate) respond(onNavigate('home'))
      else if (commandIntent === 'studio' && onNavigate) respond(onNavigate('neighbour-studio'))
      else if (commandIntent === 'follow') respond('Following you — I will keep close.')
      else if (commandIntent === 'stay') respond('Staying right here — call me when you need me.')
      else if (commandIntent === 'closer') respond('Coming closer.')
      else if (commandIntent === 'help') respond('I can guide you ("take me to the café"), open your wardrobe, shop or mirror, brief your day, set reminders ("remind me to stretch in 10 minutes"), and chat about outfits and the Lane. Try "status" for where we are.')
      else if (commandIntent === 'status') respond(`Bond level ${bond}/5. I am with you here in the Lane — ask me to guide you somewhere, open your wardrobe, or brief your day.`)
      else respond('Of course.')
      return
    }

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
      const response = await gw.luna.chat(text)
      if ((response as { source?: string }).source === 'local-deterministic') {
        setModeLabel('Local replies — live Luna is unavailable right now')
      }
      setMessages(prev => [...prev, { role: 'assistant', text: response.reply }])
      if (lunaVoice) speakLuna(response.reply, lunaVoice)
      onSay?.(`Luna: “${response.reply}”`)
      const action = response.tool_action
      if (action?.confirmation_required && action.confirmation_token) {
        const staged = (action.data as { staged?: Record<string, unknown> } | undefined)?.staged ?? {}
        setPendingAction({
          tool: action.tool,
          args: staged,
          token: action.confirmation_token,
          prompt: action.confirmation_prompt || 'Confirm this action?',
          success: confirmationSuccess(action.tool),
        })
      } else if (action && action.ok === false) {
        setError(action.note || action.error || 'Luna could not complete that action.')
      }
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
      const data = await gw.luna.briefing()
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
      <RemindersSection refreshKey={messages.length} />
      {error && <p className="ory-error" role="alert">{error}</p>}
      {pendingAction && (
        <div className="ory-codex-item ory-codex-item--unlocked" role="alertdialog" aria-label="Confirm Luna action">
          <div>
            <strong>Confirm with Luna</strong>
            <p>{pendingAction.prompt}</p>
          </div>
          <button
            type="button" className="ory-btn ory-btn--primary" disabled={busy}
            onClick={() => {
              const action = pendingAction
              setPendingAction(null)
              setBusy(true)
              setError('')
              gw.luna.executeTool(action.tool, action.args, action.token)
                .then(result => {
                  if (!result.ok) setError(result.error || 'That action could not be completed.')
                  else {
                    respond(action.success)
                    void onWorldChanged?.()
                  }
                })
                .catch(err => setError(err instanceof Error ? err.message : 'That action could not be completed.'))
                .finally(() => setBusy(false))
            }}
          >
            Confirm
          </button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setPendingAction(null)}>
            Cancel
          </button>
        </div>
      )}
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
                  gw.luna.dismissProactive(suggestion.category).catch(() => undefined)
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
            gw.luna.setMemoryOptOut(next).catch(() => setMemoryEnabled(!next))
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
              gw.luna.deleteMemory(memory.memory_id)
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

