import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import {
  askLuna, getLunaCapabilities, getLunaHistory, lunaSourceLabel, type LunaCapabilities,
  type LunaMemory, listLunaMemory, createLunaMemory, deleteLunaMemory,
  getLunaMemoryOptOut, setLunaMemoryOptOut, type LunaMemoryOptOut,
  getLunaProactive, dismissLunaProactive, type LunaProactiveSuggestion,
  type LunaChatResponse,
} from '../lib/lunaChat'
import { Card, buttonStyle } from '../components/ui'
import { AvatarCustomisation, type AvatarColors, type AvatarProps, type AvatarType } from '../components/AvatarCustomisation'
import type { Notify } from '../hooks/useToast'
import type { Dispatch, SetStateAction } from 'react'

const fail = (toast: Notify, label: string) => (e: unknown) =>
  toast(`${label}${e instanceof Error && e.message ? ` (${e.message})` : ''}`)

const pre = { whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: '0.8rem', background: 'var(--ory-panel)', padding: '0.75rem', borderRadius: 8, marginTop: '1rem', maxHeight: 320, overflow: 'auto' } as const

type WardrobeItem = { id?: string | number; name?: string; category?: string; color?: string; image_url?: string }

export function WyaPage({ toast }: { toast: Notify }) {
  const [items, setItems] = useState<WardrobeItem[] | null>(null)
  const [recs, setRecs] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const browse = () => {
    setBusy(true)
    setItems(null)
    api('/api/wardrobe/browse', { method: 'POST' })
      .then(data => setItems(data?.items ?? []))
      .catch(fail(toast, 'Wardrobe browse failed'))
      .finally(() => setBusy(false))
  }

  const recommend = () => {
    setBusy(true)
    api('/api/wardrobe/outfit-recommendations', { method: 'POST', body: JSON.stringify({}) })
      .then(data => setRecs(data?.recommendations ?? null))
      .catch(fail(toast, 'Recommendations failed'))
      .finally(() => setBusy(false))
  }

  return (
    <Card title="WYA — Wardrobe Intelligence" color="var(--ory-wya)" description="Your own WYA wardrobe and AI outfit recommendations.">
      <button style={buttonStyle('var(--ory-success)')} onClick={browse} disabled={busy}>Browse Wardrobe →</button>
      <button style={buttonStyle('var(--ory-success)')} onClick={recommend} disabled={busy}>Get Outfit Recommendations →</button>
      {items && (items.length === 0
        ? <p style={{ color: 'var(--ory-muted)' }}>Your WYA wardrobe is empty.</p>
        : (
          <ul style={{ listStyle: 'none', padding: 0, display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 10, marginTop: '1rem' }}>
            {items.map((it, i) => (
              <li key={it.id ?? i} style={{ background: 'var(--ory-panel)', borderRadius: 8, padding: 10 }}>
                {it.image_url && <img src={it.image_url} alt={it.name ?? 'garment'} style={{ width: '100%', height: 110, objectFit: 'cover', borderRadius: 6 }} />}
                <strong>{it.name ?? 'Item'}</strong>
                <div style={{ color: 'var(--ory-muted)', fontSize: '0.8rem' }}>{[it.category, it.color].filter(Boolean).join(' · ')}</div>
              </li>
            ))}
          </ul>
        ))}
      {recs != null && <pre style={pre} aria-label="Outfit recommendations">{JSON.stringify(recs, null, 2)}</pre>}
    </Card>
  )
}

export function TryOnPage({ toast, avatarType, setAvatarType, avatarColors, setAvatarColors, avatarProps: _avatarProps, setAvatarProps }: {
  toast: Notify
  avatarType: AvatarType
  setAvatarType: Dispatch<SetStateAction<AvatarType>>
  avatarColors: AvatarColors
  setAvatarColors: Dispatch<SetStateAction<AvatarColors>>
  avatarProps: AvatarProps
  setAvatarProps: Dispatch<SetStateAction<AvatarProps>>
}) {
  const [garments, setGarments] = useState<WardrobeItem[]>([])
  const [garmentUrl, setGarmentUrl] = useState('')
  const [category, setCategory] = useState('top')
  const [stand, setStand] = useState('feminine')
  const [resultUrl, setResultUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const loadWardrobe = () =>
    api('/api/wardrobe/browse', { method: 'POST' })
      .then(data => setGarments((data?.items ?? []).filter((i: WardrobeItem) => i.image_url)))
      .catch(fail(toast, 'Could not load your WYA wardrobe'))

  const generate = () => {
    setBusy(true)
    setResultUrl(null)
    api('/api/tryon/generate', { method: 'POST', body: JSON.stringify({ garment_image_url: garmentUrl, category, avatar: stand }) })
      .then(data => (data?.url ? setResultUrl(data.url) : toast('TryOn returned no image')))
      .catch(fail(toast, 'Try-on failed'))
      .finally(() => setBusy(false))
  }

  const input = { width: '100%', boxSizing: 'border-box', padding: '0.6rem', borderRadius: 8, border: '1px solid var(--ory-tryon)', background: 'var(--ory-panel)', color: 'var(--ory-text)', marginTop: 8 } as const

  return (
    <>
      <Card title="TryOn — Virtual Fitting Room" color="var(--ory-tryon)" description="Image-based preview: the garment is dressed onto TryOn's stand-in body (not a 3D cloth simulation).">
        <button style={buttonStyle('var(--ory-tryon)')} onClick={() => void loadWardrobe()}>Pick from my WYA wardrobe →</button>
        {garments.length > 0 && (
          <select aria-label="Garment" style={input} value={garmentUrl} onChange={e => setGarmentUrl(e.target.value)}>
            <option value="">Choose a garment…</option>
            {garments.map((g, i) => <option key={g.id ?? i} value={g.image_url}>{g.name ?? 'Item'}</option>)}
          </select>
        )}
        <input aria-label="Garment image URL" style={input} placeholder="…or paste a garment image URL" value={garmentUrl} onChange={e => setGarmentUrl(e.target.value)} />
        <select aria-label="Category" style={input} value={category} onChange={e => setCategory(e.target.value)}>
          <option value="top">Top</option><option value="dress">Dress</option><option value="jacket">Jacket</option><option value="bottom">Bottom</option>
        </select>
        <select aria-label="Stand-in body" style={input} value={stand} onChange={e => setStand(e.target.value)}>
          <option value="feminine">Feminine</option><option value="masculine">Masculine</option>
        </select>
        <button style={buttonStyle('var(--ory-tryon)')} onClick={generate} disabled={busy || !garmentUrl}>{busy ? 'Generating…' : 'Generate Try-On →'}</button>
        {resultUrl && <img src={resultUrl} alt="Generated try-on result" style={{ width: '100%', maxWidth: 420, borderRadius: 10, marginTop: '1rem' }} />}
      </Card>
      <AvatarCustomisation
        avatarType={avatarType}
        setAvatarType={setAvatarType}
        avatarColors={avatarColors}
        setAvatarColors={setAvatarColors}
        setAvatarProps={setAvatarProps}
        fullBodyImage={_avatarProps.fullBodyImage}
      />
    </>
  )
}

export function VelarisPage({ toast }: { toast: Notify }) {
  const [result, setResult] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const run = (label: string, call: () => Promise<unknown>) => {
    setBusy(true)
    setResult(null)
    return call()
      .then(setResult)
      .catch(fail(toast, label))
      .finally(() => setBusy(false))
  }
  return (
    <Card title="VELARIS — Jewellery Boutique" color="var(--ory-velaris)" description="AI-generated jewellery designs and trends.">
      <button style={buttonStyle('var(--ory-velaris)')} disabled={busy} onClick={() => void run('Failed to load trends', () => api('/api/jewellery/designs'))}>
        {busy ? 'Working…' : 'Design Trends →'}
      </button>
      <button
        style={buttonStyle('var(--ory-velaris)')}
        disabled={busy}
        onClick={() => void run('Design generation failed', () =>
          api('/api/jewellery/generate-design', { method: 'POST', body: JSON.stringify({ gemstone: 'diamond', metal: 'gold', occasion: 'gift' }) }))}
      >
        Generate Design →
      </button>
      {result != null && <pre role="status" style={pre} aria-label="VELARIS result">{JSON.stringify(result, null, 2).slice(0, 4000)}</pre>}
    </Card>
  )
}

type LunaTurn = { id: number; role: 'user' | 'luna' | 'error'; text: string; source?: string; details?: string }

export function LunaPage({ toast }: { toast: Notify }) {
  const [input, setInput] = useState('I need an outfit for a summer wedding')
  const [intent, setIntent] = useState('outfit-help')
  const [capabilities, setCapabilities] = useState<LunaCapabilities | null>(null)
  const [turns, setTurns] = useState<LunaTurn[]>([])
  const [lastContext, setLastContext] = useState<unknown>(null)
  const [lastIntent, setLastIntent] = useState<NonNullable<LunaChatResponse['intent_detail']> | null>(null)
  const [lastMemory, setLastMemory] = useState<NonNullable<LunaChatResponse['memory']> | null>(null)
  const [busy, setBusy] = useState(false)
  const [memoryBusy, setMemoryBusy] = useState(false)
  const [memories, setMemories] = useState<LunaMemory[]>([])
  const [memoryOptOut, setMemoryOptOut] = useState<LunaMemoryOptOut | null>(null)
  const [suggestions, setSuggestions] = useState<LunaProactiveSuggestion[]>([])
  const turnId = useRef(0)

  useEffect(() => {
    let active = true
    getLunaCapabilities()
      .then(data => {
        if (!active) return
        setCapabilities(data)
        setIntent(data.intents[0] ?? 'outfit-help')
        if (!data.conversation_history) return Promise.resolve()
        return getLunaHistory()
          .then(history => {
            if (!active) return
            setTurns(history.messages.map(message => ({
              id: ++turnId.current,
              role: message.role === 'user' ? 'user' : 'luna',
              text: message.text,
              source: lunaSourceLabel(history.mode, history.source),
            })))
          })
          .catch(() => {})
      })
      .catch(() => {})
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    Promise.all([
      getLunaMemoryOptOut().catch(() => null),
      getLunaProactive().catch(() => null),
    ]).then(([optOut, proactive]) => {
      if (!active) return
      if (optOut) setMemoryOptOut(optOut)
      if (proactive) setSuggestions(proactive.suggestions ?? [])
    }).catch(() => {})
    return () => { active = false }
  }, [])

  const refreshMemories = () => {
    listLunaMemory({ limit: 20 })
      .then(data => { if (data.memories) setMemories(data.memories) })
      .catch(() => {})
  }

  const ask = () => {
    const message = input.trim()
    if (!message || busy) return
    const userId = ++turnId.current
    setBusy(true)
    setInput('')
    setTurns(previous => [...previous, { id: userId, role: 'user', text: message }])
    askLuna(message, intent)
      .then(data => {
        const hasValue = (value: unknown) => value != null && (!Array.isArray(value) || value.length > 0)
        const structured: Record<string, unknown> = {}
        if (hasValue(data.outfits)) structured.outfits = data.outfits
        if (hasValue(data.gap_analysis)) structured.gap_analysis = data.gap_analysis
        const details = Object.keys(structured).length ? JSON.stringify(structured, null, 2) : undefined
        setLastContext(data.context ?? null)
        setLastIntent(data.intent_detail ?? null)
        setLastMemory(data.memory ?? null)
        setTurns(previous => [...previous, {
          id: ++turnId.current,
          role: 'luna',
          text: data.reply || 'Luna had no reply.',
          source: lunaSourceLabel(data.mode, data.source),
          details,
        }])
        void refreshMemories()
      })
      .catch((e: unknown) => {
        fail(toast, 'Luna chat failed')(e)
        setTurns(previous => [...previous, {
          id: ++turnId.current,
          role: 'error',
          text: `Luna chat failed: ${e instanceof Error && e.message ? e.message : 'unknown error'}`,
          source: 'Error',
        }])
      })
      .finally(() => setBusy(false))
  }

  const addMemory = () => {
    const content = window.prompt('What would you like Luna to remember?')
    if (!content || memoryBusy) return
    setMemoryBusy(true)
    createLunaMemory({ category: 'long_term', content, source: 'user', approved: true })
      .then(() => { refreshMemories(); toast('Memory saved') })
      .catch(fail(toast, 'Could not save memory'))
      .finally(() => setMemoryBusy(false))
  }

  const removeMemory = (memory_id: string) => {
    if (!window.confirm('Remove this memory?')) return
    deleteLunaMemory(memory_id)
      .then(() => { refreshMemories(); toast('Memory removed') })
      .catch(fail(toast, 'Could not remove memory'))
  }

  const toggleOptOut = () => {
    if (!memoryOptOut) return
    setMemoryBusy(true)
    setLunaMemoryOptOut(!memoryOptOut.memory_enabled)
      .then(updated => { setMemoryOptOut(updated); toast(updated.memory_enabled ? 'Memory enabled' : 'Memory disabled') })
      .catch(fail(toast, 'Could not update memory setting'))
      .finally(() => setMemoryBusy(false))
  }

  const dismissSuggestion = (category: string) => {
    dismissLunaProactive(category)
      .then(() => setSuggestions(prev => prev.filter(s => s.category !== category)))
      .catch(() => {})
  }

  const sourceLabel = capabilities ? lunaSourceLabel(capabilities.mode, capabilities.source) : 'Checking Luna source…'

  const memoryList = memories.map(m => (
    <article key={m.memory_id} style={{
      display: 'flex', alignItems: 'center', gap: 8, background: 'var(--ory-panel)',
      borderRadius: 8, padding: '6px 10px', marginBottom: 6, fontSize: '0.75rem', color: 'var(--ory-text)',
    }}>
      <span style={{ color: 'var(--ory-muted)', fontSize: '0.65rem', textTransform: 'uppercase' }}>{m.category}</span>
      <span style={{ flex: 1 }}>{m.content}</span>
      {m.approved ? <span style={{ color: 'var(--ory-success)', fontSize: '0.65rem' }}>approved</span> : null}
      <button type="button" onClick={() => removeMemory(m.memory_id)} style={{
        background: 'transparent', border: '1px solid var(--ory-line-strong)', color: 'var(--ory-muted)',
        borderRadius: 4, padding: '2px 8px', cursor: 'pointer', fontSize: '0.65rem',
      }}>Remove</button>
    </article>
  ))

  return (
    <Card title="luna-stylist — AI Fashion Chatbot" color="var(--ory-luna)" description="Chat with Luna for style advice and outfit suggestions.">
      <p role="status" style={{ color: 'var(--ory-luna)', marginBottom: '0.75rem' }}>Source: {sourceLabel}</p>
      <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.75rem' }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !busy && ask()}
          aria-label="Message for Luna"
          style={{ flex: 1, padding: '0.7rem', borderRadius: 8, border: '1px solid var(--ory-luna)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}
        />
        <select
          aria-label="Luna intent"
          value={intent}
          onChange={e => setIntent(e.target.value)}
          style={{ borderRadius: 8, border: '1px solid var(--ory-luna)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}
        >
          {(capabilities?.intents ?? ['outfit-help', 'gap-analysis']).map(value => (
            <option key={value} value={value}>{value}</option>
          ))}
        </select>
        <button style={buttonStyle('var(--ory-luna)')} onClick={ask} disabled={busy}>
          {busy ? 'Thinking…' : 'Ask Luna →'}
        </button>
      </div>
      {lastIntent && (
        <div role="status" aria-label="Luna intent" style={{
          background: 'var(--ory-panel)', border: '1px solid var(--ory-line-strong)', borderRadius: 8, padding: '6px 10px',
          marginBottom: '0.75rem', fontSize: '0.7rem', color: 'var(--ory-muted)',
        }}>
          <strong>Intent:</strong> {lastIntent.resolved} &middot;
          <strong>detected:</strong> {lastIntent.detected} &middot;
          <strong>confidence:</strong> {(lastIntent.confidence * 100).toFixed(0)}%{lastIntent.should_clarify
            ? ` — ${lastIntent.clarification}` : ''}
        </div>
      )}
      {lastContext != null && (
        <details style={{
          background: 'var(--ory-panel)', border: '1px solid var(--ory-line-strong)', borderRadius: 8, padding: '6px 10px',
          marginBottom: '0.75rem', fontSize: '0.7rem', color: 'var(--ory-muted)',
        }}>
          <summary style={{ color: 'var(--ory-text)', cursor: 'pointer' }}>Context snapshot (authenticated)</summary>
          <pre style={{ marginTop: '0.5rem', whiteSpace: 'pre-wrap', fontSize: '0.65rem' }}>{JSON.stringify(lastContext, null, 2).slice(0, 3000)}</pre>
        </details>
      )}
      {lastMemory && lastMemory.enabled && lastMemory.memories && lastMemory.memories.length > 0 && (
        <div style={{ marginBottom: '0.75rem', fontSize: '0.7rem', color: 'var(--ory-muted)' }}>
          <strong>Relevant memory:</strong>{' '}
          {lastMemory.memories.slice(0, 3).map((m: unknown, i: number) => <span key={i}>{String((m as { content?: unknown }).content)}${i < 2 ? '; ' : ''}</span>)}
        </div>
      )}
      <div role="log" aria-label="Luna conversation">
        {turns.map(turn => (
          <article key={turn.id} style={{ marginTop: '0.75rem', color: turn.role === 'error' ? 'var(--ory-danger)' : 'var(--ory-text)' }}>
            <strong>{turn.role === 'user' ? 'You' : turn.role === 'error' ? 'Error' : `Luna · ${turn.source ?? 'Unknown source'}`}</strong>
            <p style={{ margin: '0.25rem 0', whiteSpace: 'pre-wrap' }}>{turn.text}</p>
            {turn.details && <pre style={pre}>{turn.details}</pre>}
          </article>
        ))}
      </div>

      <section style={{ marginTop: '1.5rem', paddingTop: '1rem', borderTop: '1px solid var(--ory-line-strong)' }}>
        <h3 style={{ margin: '0 0 0.5rem 0', fontSize: '0.85rem', color: 'var(--ory-text)' }}>Personal memory</h3>
        {memoryOptOut == null ? <p style={{ fontSize: '0.7rem', color: 'var(--ory-muted)' }}>Loading memory setting…</p> : (
          <>
            <p style={{ fontSize: '0.75rem', color: 'var(--ory-muted)', marginBottom: '0.5rem' }}>
              Personal memory is {memoryOptOut.memory_enabled ? 'enabled' : 'disabled'}.
            </p>
            <button type="button" onClick={toggleOptOut} disabled={memoryBusy}
              style={{ background: memoryOptOut.memory_enabled ? 'var(--ory-danger)' : 'var(--ory-success)', border: 'none',
                color: '#fff', borderRadius: 6, padding: '4px 10px', cursor: 'pointer', fontSize: '0.7rem' }}>
              {memoryBusy ? 'Updating…' : (memoryOptOut.memory_enabled ? 'Disable memory' : 'Enable memory')}
            </button>
            &nbsp;
            <button type="button" onClick={addMemory} disabled={memoryBusy}
              style={buttonStyle('var(--ory-gold)')}>Add memory →</button>
            {memories.length > 0 && (
              <div style={{ marginTop: '0.5rem' }}>{memoryList}</div>
            )}
            {memories.length === 0 && memoryOptOut.memory_enabled && (
              <p style={{ fontSize: '0.7rem', color: 'var(--ory-muted)' }}>No memories yet. Add one above.</p>
            )}
          </>
        )}
      </section>

      <section style={{ marginTop: '1.5rem', paddingTop: '1rem', borderTop: '1px solid var(--ory-line-strong)' }}>
        <h3 style={{ margin: '0 0 0.5rem 0', fontSize: '0.85rem', color: 'var(--ory-text)' }}>Proactive suggestions</h3>
        {suggestions.length === 0 ? (
          <p style={{ fontSize: '0.7rem', color: 'var(--ory-muted)' }}>No proactive suggestions right now.</p>
        ) : (
          suggestions.map(s => (
            <article key={`${s.category}-${s.title}`} style={{
              display: 'flex', alignItems: 'start', gap: 8, background: 'var(--ory-panel)',
              borderRadius: 8, padding: '8px 10px', marginBottom: 6, fontSize: '0.75rem', color: 'var(--ory-text)',
            }}>
              <div style={{ flex: 1 }}>
                <strong style={{ color: 'var(--ory-tryon)' }}>{s.category}</strong> &middot;
                <strong>{s.title}</strong>
                <p style={{ margin: '0.25rem 0', color: 'var(--ory-text)' }}>{s.body}</p>
              </div>
              <button type="button" onClick={() => dismissSuggestion(s.category)} style={{
                background: 'transparent', border: '1px solid var(--ory-line-strong)', color: 'var(--ory-muted)',
                borderRadius: 4, padding: '4px 8px', cursor: 'pointer', fontSize: '0.65rem',
              }}>Dismiss</button>
            </article>
          ))
        )}
      </section>
    </Card>
  )
}
