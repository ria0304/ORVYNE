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
import { AvatarPreview } from '../components/AvatarPreview'
import type { AvatarProps } from '../components/AvatarCustomisation'
import type { Notify } from '../hooks/useToast'
import { avatarOutfitPieces, velarisDesignToOutfitItem, wyaGarmentToOutfitItem, type AvatarOutfitItem, type AvatarOutfitSlot } from '../lib/avatarOutfit'
import type { VelarisDesignSummary } from '../components/VelarisWorkspace'
import { WardrobeWorkspace } from '../components/WardrobeWorkspace'
import { normalizeWearLog, recordWear, type WearLog } from '../lib/wearTracking'
import { buildFitting, STAND_IN_PREVIEW_ENABLED } from '../lib/tryOnFitting'
import { savedLookOutfit, savedLookSummary, tryOnLookItems, type SavedLook } from '../lib/looks'
import type { WardrobeItem as WyaWardrobeItem } from '../lib/wardrobe3d'


const fail = (toast: Notify, label: string) => (e: unknown) =>
  toast(`${label}${e instanceof Error && e.message ? ` (${e.message})` : ''}`)

const pre = { whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: '0.8rem', background: 'var(--ory-panel)', padding: '0.75rem', borderRadius: 8, marginTop: '1rem', maxHeight: 320, overflow: 'auto' } as const

type WardrobeListItem = { id?: string | number; name?: string; category?: string; color?: string; image_url?: string; sustainability_score?: number; fabric?: string; brand?: string; item_id?: string }
type WardrobeItem = WardrobeListItem

export function WyaPage({ toast, avatarProps, avatarOutfit, onEquipOutfit, onClearOutfitSlot }: {
  toast: Notify
  avatarProps?: AvatarProps
  avatarOutfit?: AvatarOutfitItem[]
  onEquipOutfit?: (item: AvatarOutfitItem) => void
  onClearOutfitSlot?: (slot: AvatarOutfitSlot) => void
}) {
  const [items, setItems] = useState<WardrobeItem[] | null>(null)
  const [recs, setRecs] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [browseError, setBrowseError] = useState<string | null>(null)
  const [wearLog, setWearLog] = useState<WearLog>({})

  useEffect(() => {
    let active = true
    api<{ items?: unknown }>('/api/identity/wear')
      .then(result => { if (active) setWearLog(normalizeWearLog(result?.items)) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  const equipGarment = (item: WyaWardrobeItem) => {
    if (!onEquipOutfit) return
    onEquipOutfit(wyaGarmentToOutfitItem(item))
    const nowIso = new Date().toISOString()
    setWearLog(prev => recordWear(prev, item.item_id, nowIso))
    void api('/api/identity/wear', {
      method: 'POST',
      body: JSON.stringify({ item_id: item.item_id, count_delta: 1, last_worn_at: nowIso }),
    }).catch(() => undefined)
    toast(`Now wearing ${item.name ?? item.item_id} on your shared avatar`)
  }

  const browse = () => {
    setBusy(true)
    setItems(null)
    setBrowseError(null)
    api('/api/wardrobe/browse', { method: 'POST' })
      .then(data => setItems(data?.items ?? []))
      .catch(e => { setBrowseError(e instanceof Error ? e.message : 'Wardrobe browse failed'); fail(toast, 'Wardrobe browse failed')(e) })
      .finally(() => setBusy(false))
  }

  useEffect(() => { browse() }, [])

  const recommend = () => {
    setBusy(true)
    api('/api/wardrobe/outfit-recommendations', { method: 'POST', body: JSON.stringify({}) })
      .then(data => setRecs(data?.recommendations ?? null))
      .catch(fail(toast, 'Recommendations failed'))
      .finally(() => setBusy(false))
  }

  return (
    <div className="ory-editorial" data-domain="wya">
      <header className="ory-editorial-masthead">
        <div>
          <span className="ory-editorial-kicker">WYA · Wardrobe intelligence</span>
          <h1>Your wardrobe, dressed for the world.</h1>
          <p className="ory-editorial-lede">Browse the garments you already own in WYA, then turn them into recommendations and hanger-ready 3D pieces for your home.</p>
        </div>
        <div className="ory-editorial-meta">
          <strong>WYA linked</strong>
          <span>Wardrobe · Outfit intelligence</span>
          <span>Personal style memory</span>
        </div>
      </header>
      <div className="ory-editorial-grid">
        <section className="ory-editorial-panel">
          <h2>Wardrobe index</h2>
          <p>Every piece stays in your WYA account. ORVYNE only reads it when you ask.</p>
          <div className="ory-editorial-actions">
            <button className="ory-btn" onClick={browse} disabled={busy}>Browse Wardrobe →</button>
            <button className="ory-btn" onClick={recommend} disabled={busy}>Get Outfit Recommendations →</button>
          </div>
          {items && (items.length === 0
            ? <p>Your WYA wardrobe is empty.</p>
            : (
              <ul className="ory-editorial-products">
                {items.map((it, i) => (
                  <li key={it.id ?? i} className="ory-editorial-product">
                    {it.image_url && <img src={it.image_url} alt={it.name ?? 'garment'} />}
                    <div className="ory-editorial-product-body">
                      <strong>{it.name ?? 'Item'}</strong>
                      <span>{[it.category, it.color, it.fabric, typeof it.sustainability_score === 'number' ? `Sustainability ${it.sustainability_score}/100` : null].filter(Boolean).join(' · ')}</span>
                    </div>
                  </li>
                ))}
              </ul>
            ))}
        </section>
        <section className="ory-editorial-panel">
          <h2>Wear it in ORVYNE</h2>
          <p>Selected garments preview and equip on the same shared avatar used in your home, the street, TryOn and VELARIS.</p>
          <WardrobeWorkspace
            items={(items ?? []) as unknown as WyaWardrobeItem[]}
            loading={busy && items === null}
            error={browseError}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onRetry={browse}
            equippedItem={avatarOutfit?.find(item => item.source === 'wya' && item.item_id === selectedId) ?? null}
            onEquip={equipGarment}
            onUnequip={slot => onClearOutfitSlot?.(slot)}
            avatarProps={avatarProps}
            avatarOutfit={avatarOutfit}
            wearLog={wearLog}
          />
        </section>
        <section className="ory-editorial-panel">
          <h2>The edit</h2>
          {recs != null
            ? <pre className="ory-editorial-output" aria-label="Outfit recommendations">{JSON.stringify(recs, null, 2)}</pre>
            : <p className="ory-editorial-note">Ask WYA for a fresh edit built around the pieces you already own.</p>}
        </section>
      </div>
    </div>
  )
}

export function TryOnPage({ toast, avatarProps, avatarOutfit, onEquipOutfit, onClearOutfitSlot, onRestoreOutfit }: {
  toast: Notify
  avatarProps: AvatarProps
  avatarOutfit: AvatarOutfitItem[]
  onEquipOutfit: (item: AvatarOutfitItem) => void
  onClearOutfitSlot: (slot: AvatarOutfitSlot) => void
  onRestoreOutfit: (items: AvatarOutfitItem[]) => void
}) {
  const [garments, setGarments] = useState<WardrobeItem[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [resultUrl, setResultUrl] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [browseError, setBrowseError] = useState<string | null>(null)
  const [previewError, setPreviewError] = useState<string | null>(null)
  const [savedLooks, setSavedLooks] = useState<SavedLook[] | null>(null)
  const [looksLoading, setLooksLoading] = useState(false)
  const [looksError, setLooksError] = useState<string | null>(null)
  const [lookName, setLookName] = useState('')
  const [lookBusy, setLookBusy] = useState(false)

  const loadWardrobe = () => {
    setLoading(true)
    setBrowseError(null)
    api('/api/wardrobe/browse', { method: 'POST' })
      .then(data => setGarments(((data?.items ?? []) as WardrobeItem[]).filter(i => i.image_url)))
      .catch(e => { const msg = e instanceof Error && e.message ? e.message : 'Could not load your WYA wardrobe'; setBrowseError(msg); toast(msg) })
      .finally(() => setLoading(false))
  }

  const loadLooks = () => {
    setLooksLoading(true)
    setLooksError(null)
    api<{ looks?: SavedLook[] }>('/api/integrate/looks')
      .then(data => setSavedLooks(Array.isArray(data?.looks) ? data.looks : []))
      .catch(e => { setSavedLooks(null); setLooksError(e instanceof Error ? e.message : 'Saved looks unavailable') })
      .finally(() => setLooksLoading(false))
  }

  useEffect(() => { void loadWardrobe(); void loadLooks() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const selected = garments.find(g => String(g.id ?? '') === selectedId) ?? null
  const garmentUrl = selected?.image_url ?? ''

  const generate = () => {
    if (!garmentUrl) return
    setBusy(true)
    setResultUrl(null)
    setPreviewError(null)
    api('/api/tryon/generate', { method: 'POST', body: JSON.stringify({ garment_image_url: garmentUrl, category: selected?.category ?? 'top' }) })
      .then(data => (data?.url ? setResultUrl(data.url) : setPreviewError('TryOn returned no image')))
      .catch(e => { const msg = e instanceof Error && e.message ? e.message : 'Try-on failed'; setPreviewError(msg); toast(msg) })
      .finally(() => setBusy(false))
  }

  const wearSavedLook = (look: SavedLook) => {
    const saved = savedLookOutfit(look)
    if (!saved.length) {
      toast('That look has no avatar outfit to wear')
      return
    }
    onRestoreOutfit(saved)
    const savedPreview = look.items.find(item => item.kind === 'tryon_preview')
    setResultUrl(typeof savedPreview?.url === 'string' ? savedPreview.url : null)
    setPreviewError(null)
    toast(`Wearing saved look: ${look.name}`)
  }

  const saveCurrentLook = () => {
    if (!selected) {
      toast('Select a garment before saving a look')
      return
    }
    setLookBusy(true)
    api('/api/integrate/save-look', {
      method: 'POST',
      body: JSON.stringify({
        name: lookName.trim() || `${selected.name ?? 'WYA'} look`,
        garment_type: selected.category ?? 'outfit',
        items: tryOnLookItems(selected, avatarOutfit, resultUrl),
      }),
    })
      .then(() => {
        setLookName('')
        toast('Look saved and synced')
        loadLooks()
      })
      .catch(e => toast(`Look could not be saved: ${e instanceof Error ? e.message : 'unknown error'}`))
      .finally(() => setLookBusy(false))
  }

  const fitting = buildFitting(avatarOutfit, selected ? { item_id: String(selected.id ?? selected.item_id ?? ''), name: selected.name ?? 'Garment', category: selected.category, color: selected.color, image_url: selected.image_url } : null)
  const fittingPieces = avatarOutfitPieces(fitting.outfit)

  return (
    <div className="ory-editorial" data-domain="tryon">
      <header className="ory-editorial-masthead">
        <div>
          <span className="ory-editorial-kicker">TryOn · Virtual fitting room</span>
          <h1>See the piece on your avatar.</h1>
          <p className="ory-editorial-lede">TryOn fits garments onto your saved ORVYNE avatar. The 3D view shows colour and garment type on the same saved avatar you use at home, on the street and in the mall (not cloth simulation).</p>
        </div>
        <div className="ory-editorial-meta">
          <strong>TryOn preview</strong>
          <span>Garment from WYA</span>
          <span>Your saved avatar</span>
        </div>
      </header>
      <div className="ory-editorial-grid">
        <section className="ory-editorial-panel">
          <h2>Fitting room</h2>
          <p>Choose a garment from your WYA wardrobe.</p>
          <div className="ory-editorial-actions">
            <button className="ory-btn" onClick={() => void loadWardrobe()}>Refresh wardrobe →</button>
          </div>
          {loading && <p className="ory-editorial-note">Loading WYA garments…</p>}
          {browseError && <p role="alert" className="ory-editorial-note" style={{ color: 'var(--ory-danger)' }}>{browseError}</p>}
          {!loading && !browseError && garments.length === 0 && <p className="ory-editorial-note">No garments in WYA yet. Add items in WYA first.</p>}
          {garments.length > 0 && (
            <div className="ory-editorial-form">
              <select aria-label="Garment" className="ory-editorial-input" value={selectedId ?? ''} onChange={e => { setSelectedId(e.target.value || null); setResultUrl(null); setPreviewError(null) }}>
                <option value="">Choose a garment…</option>
                {garments.map((g, i) => <option key={g.id ?? i} value={String(g.id ?? '')}>{g.name ?? 'Item'}</option>)}
              </select>
            </div>
          )}
          <div className="ory-editorial-actions" style={{ marginTop: 12 }}>
            {STAND_IN_PREVIEW_ENABLED && <button className="ory-btn" onClick={generate} disabled={busy || !garmentUrl}>{busy ? 'Generating…' : 'Generate photo preview →'}</button>}
            {selected && (
              <button className="ory-btn ory-btn--ghost" onClick={() => { const item = wyaGarmentToOutfitItem({ item_id: String(selected.id ?? selected.item_id ?? ''), name: selected.name, category: selected.category, color: selected.color, image_url: selected.image_url } as WyaWardrobeItem); if (item) onEquipOutfit(item) }}>Wear on my avatar</button>
            )}
            {fitting.status === 'worn' && fitting.candidate && (
              <button className="ory-btn ory-btn--ghost" onClick={() => onClearOutfitSlot(fitting.candidate!.slot)}>Take off</button>
            )}
          </div>
          {previewError && <p role="alert" className="ory-editorial-note" style={{ color: 'var(--ory-danger)' }}>{previewError}</p>}
        </section>
        <section className="ory-editorial-panel">
          <h2>Your avatar</h2>
          <AvatarPreview avatarProps={avatarProps} avatarOutfit={fittingPieces} height={320} />
          <p className="ory-editorial-note" style={{ marginTop: 8 }}>
            {fitting.status === 'none' && 'This is your saved avatar. Select a garment to see it on you.'}
            {fitting.status === 'trying' && `Trying ${fitting.candidate?.name ?? 'garment'} on your saved avatar. Not saved until you choose “Wear on my avatar”.`}
            {fitting.status === 'worn' && `You are wearing ${fitting.candidate?.name ?? 'this garment'}.`}
          </p>
        </section>
        {STAND_IN_PREVIEW_ENABLED && resultUrl && (
          <section className="ory-editorial-panel ory-editorial-panel--wide">
            <h2>Photo preview</h2>
            <img src={resultUrl} alt="Generated TryOn photo preview" style={{ width: '100%', maxWidth: 420, borderRadius: 'var(--ory-radius-md)', marginTop: 'var(--ory-space-4)' }} />
            <p className="ory-editorial-note" style={{ marginTop: 8 }}>Photo preview from the TryOn service. The 3D avatar above is your saved ORVYNE avatar.</p>
          </section>
        )}
        <section className="ory-editorial-panel ory-editorial-panel--wide">
          <h2>Saved looks</h2>
          <p className="ory-editorial-note">Looks saved here and in your home sync to the same avatar used everywhere in ORVYNE.</p>
          <div className="ory-editorial-actions">
            <input
              aria-label="Name this look"
              className="ory-editorial-input"
              placeholder={selected ? `${selected.name ?? 'Garment'} look` : 'Select a garment first'}
              value={lookName}
              onChange={event => setLookName(event.target.value)}
            />
            <button className="ory-btn" onClick={saveCurrentLook} disabled={lookBusy || !selected}>
              {lookBusy ? 'Saving…' : 'Save this look →'}
            </button>
            <button className="ory-btn ory-btn--ghost" onClick={loadLooks} disabled={looksLoading}>
              {looksLoading ? 'Loading…' : 'Refresh →'}
            </button>
          </div>
          {looksError && <p role="alert" className="ory-editorial-note" style={{ color: 'var(--ory-danger)' }}>{looksError}</p>}
          {savedLooks == null && !looksLoading && !looksError && <p className="ory-editorial-note">Saved looks unavailable.</p>}
          {savedLooks && savedLooks.length === 0 && <p className="ory-editorial-note">No saved looks yet. Wear something, then save it here.</p>}
          {savedLooks && savedLooks.length > 0 && (
            <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
              {savedLooks.map(look => (
                <article key={look.look_id} style={{
                  display: 'flex', alignItems: 'center', gap: 12, background: 'var(--ory-panel)',
                  borderRadius: 8, padding: '8px 12px', color: 'var(--ory-text)',
                }}>
                  <div style={{ flex: 1 }}>
                    <strong>{look.name || 'Untitled look'}</strong>
                    <div className="ory-editorial-note">{savedLookSummary(look)}</div>
                  </div>
                  <button className="ory-btn ory-btn--ghost" onClick={() => wearSavedLook(look)}>Wear this look</button>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

export function VelarisPage({ toast, avatarProps, avatarOutfit, onEquipOutfit, onClearOutfitSlot }: {
  toast: Notify
  avatarProps?: AvatarProps
  avatarOutfit?: AvatarOutfitItem[]
  onEquipOutfit?: (item: AvatarOutfitItem) => void
  onClearOutfitSlot?: (slot: AvatarOutfitSlot) => void
}) {
  const [form, setForm] = useState({ jewelry_type: 'ring', gemstone: 'diamond', metal: 'yellow gold', carat: '1', shape: 'round', notes: '' })
  const [design, setDesign] = useState<VelarisDesignSummary | null>(null)
  const [meshStats, setMeshStats] = useState<{ vertex_count?: number; face_count?: number; watertight?: boolean; format?: string } | null>(null)
  const [trends, setTrends] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const setField = (field: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm(prev => ({ ...prev, [field]: e.target.value }))

  const loadTrends = async () => {
    setBusy(true); setError(null)
    try {
      const result = await api<Record<string, unknown>>('/api/jewellery/designs')
      const raw = Array.isArray(result?.trendingStyles) ? result.trendingStyles
        : Array.isArray(result?.designs) ? result.designs
        : Array.isArray(result?.items) ? result.items : []
      setTrends(raw.map(entry => typeof entry === 'string' ? entry : String((entry as Record<string, unknown>)?.name ?? (entry as Record<string, unknown>)?.title ?? 'Design')).slice(0, 12))
    } catch (e) { setError(e instanceof Error ? e.message : 'Failed to load trends') }
    finally { setBusy(false) }
  }

  const generateDesign = async () => {
    setBusy(true); setError(null); setDesign(null); setMeshStats(null)
    try {
      const prompt = [form.notes.trim(), `${form.jewelry_type} with ${form.gemstone} in ${form.metal}, ${form.carat} carat ${form.shape}`].filter(Boolean).join(' — ')
      const result = await api<Record<string, unknown>>('/api/jewellery/generate-design', {
        method: 'POST',
        body: JSON.stringify({ prompt, inputType: 'text', style: 'Contemporary Minimalist', budget: 'Balanced', jewelry_type: form.jewelry_type, gemstone: form.gemstone, metal: form.metal, carat: Number(form.carat) || 1, shape: form.shape }),
      })
      const data = (result ?? {}) as Record<string, any>
      const spec = data.spec && typeof data.spec === 'object' ? data.spec as Record<string, any> : {}
      const hasDesign = [data.id, data.name, data.gemstone, data.jewelry_type, spec.type, spec.stone, spec.details].some(v => typeof v === 'string' && v.trim().length > 0)
      if (!hasDesign) throw new Error('VELARIS returned a design without usable details')
      const meshTypes = ['ring', 'necklace', 'pendant', 'earrings', 'bracelet']
      const rawType = String(spec.type ?? data.jewelry_type ?? form.jewelry_type).toLowerCase()
      const caratRaw = Number(spec.stoneSize ?? data.carat ?? form.carat)
      setDesign({
        id: typeof data.id === 'string' ? data.id : typeof data.design_id === 'string' ? data.design_id : undefined,
        name: typeof data.name === 'string' ? data.name : undefined,
        description: typeof spec.details === 'string' ? spec.details : typeof data.description === 'string' ? data.description : undefined,
        jewelry_type: meshTypes.includes(rawType) ? rawType : form.jewelry_type,
        gemstone: String(spec.stone ?? data.gemstone ?? form.gemstone).toLowerCase(),
        metal: String(spec.metal ?? data.metal ?? form.metal).toLowerCase(),
        carat: Number.isFinite(caratRaw) && caratRaw > 0 ? caratRaw : 1,
        shape: String(spec.shape ?? data.shape ?? form.shape).toLowerCase(),
      })
    } catch (e) { setError(e instanceof Error ? e.message : 'Design generation failed') }
    finally { setBusy(false) }
  }

  const generateMesh = async () => {
    if (!design) return
    setBusy(true); setError(null); setMeshStats(null)
    try {
      const result = await api<Record<string, unknown>>('/api/velaris/mesh', {
        method: 'POST',
        body: JSON.stringify({ jewelry_type: design.jewelry_type ?? 'ring', gemstone: design.gemstone ?? 'diamond', metal: design.metal ?? 'yellow gold', carat: design.carat ?? 1, shape: design.shape ?? 'round', description: design.description, design_id: design.id }),
      })
      if (typeof result?.mesh_url !== 'string' || !result.mesh_url) throw new Error(typeof result?.error === 'string' ? result.error : 'VELARIS did not return a mesh')
      setMeshStats({
        vertex_count: typeof result.vertex_count === 'number' ? result.vertex_count : undefined,
        face_count: typeof result.face_count === 'number' ? result.face_count : undefined,
        watertight: typeof result.watertight === 'boolean' ? result.watertight : undefined,
        format: typeof result.format === 'string' ? result.format : undefined,
      })
    } catch (e) { setError(e instanceof Error ? e.message : 'Mesh generation failed') }
    finally { setBusy(false) }
  }

  const candidate = design ? velarisDesignToOutfitItem(design) : null
  const previewOutfit = candidate
    ? avatarOutfitPieces([...(avatarOutfit ?? []).filter(item => item.slot !== candidate.slot), candidate])
    : avatarOutfitPieces(avatarOutfit ?? [])
  const equipped = candidate ? (avatarOutfit ?? []).some(item => item.source === 'velaris' && item.item_id === candidate.item_id) : false

  const equipDesign = () => {
    if (!design || !candidate || !onEquipOutfit) return
    onEquipOutfit(candidate)
    void api('/api/identity/wear', {
      method: 'POST',
      body: JSON.stringify({ item_id: candidate.item_id, count_delta: 1, last_worn_at: new Date().toISOString() }),
    }).catch(() => undefined)
    toast(`Wearing ${design.name ?? 'VELARIS jewellery'} on your shared avatar`)
  }

  const selectStyle = { width: '100%', padding: '0.45rem', background: 'var(--ory-panel)', color: 'var(--ory-text)', border: '1px solid var(--ory-line-strong)', borderRadius: 6 } as const
  return (
    <div className="ory-editorial" data-domain="velaris">
      <header className="ory-editorial-masthead">
        <div>
          <span className="ory-editorial-kicker">VELARIS · Jewellery atelier</span>
          <h1>Jewellery, commissioned in light.</h1>
          <p className="ory-editorial-lede">Design a piece, generate its mesh, and wear it on the same shared avatar used across ORVYNE. Classification is deterministic until trained checkpoints are available — no fake ML scores.</p>
        </div>
        <div className="ory-editorial-meta">
          <strong>VELARIS boutique</strong>
          <span>Trends · Design generation</span>
          <span>3D display in-world</span>
        </div>
      </header>
      {error && <p role="alert" style={{ color: 'var(--ory-danger)' }}>{error}</p>}
      <div className="ory-editorial-grid">
        <section className="ory-editorial-panel">
          <h2>Design your piece</h2>
          <label>Type<select aria-label="Jewellery type" style={selectStyle} value={form.jewelry_type} onChange={setField('jewelry_type')}>{['ring', 'necklace', 'pendant', 'earrings', 'bracelet'].map(v => <option key={v} value={v}>{v}</option>)}</select></label>
          <label>Gemstone<select aria-label="Gemstone" style={selectStyle} value={form.gemstone} onChange={setField('gemstone')}>{['diamond', 'sapphire', 'emerald', 'ruby'].map(v => <option key={v} value={v}>{v}</option>)}</select></label>
          <label>Metal<select aria-label="Metal" style={selectStyle} value={form.metal} onChange={setField('metal')}>{['yellow gold', 'white gold', 'rose gold', 'silver'].map(v => <option key={v} value={v}>{v}</option>)}</select></label>
          <label>Shape<select aria-label="Shape" style={selectStyle} value={form.shape} onChange={setField('shape')}>{['round', 'princess', 'emerald', 'oval'].map(v => <option key={v} value={v}>{v}</option>)}</select></label>
          <label>Carat<input aria-label="Carat" type="number" min="0.1" step="0.1" style={selectStyle} value={form.carat} onChange={setField('carat')} /></label>
          <label>Notes<input aria-label="Design notes" style={selectStyle} value={form.notes} onChange={setField('notes')} placeholder="e.g. for a summer wedding" /></label>
          <div className="ory-editorial-actions">
            <button className="ory-btn" disabled={busy} onClick={() => void loadTrends()}>Design Trends →</button>
            <button className="ory-btn" disabled={busy} onClick={() => void generateDesign()}>{busy ? 'Working…' : 'Generate Design →'}</button>
            <button className="ory-btn" disabled={busy || !design} onClick={() => void generateMesh()}>Generate Mesh →</button>
          </div>
          {trends.length > 0 && (
            <ul>{trends.map((trend, i) => <li key={i}>{trend}</li>)}</ul>
          )}
        </section>
        <section className="ory-editorial-panel">
          <h2>Preview &amp; wear</h2>
          {design ? (
            <>
              <p><strong>{design.name ?? 'Custom design'}</strong> — {design.jewelry_type} · {design.gemstone} · {design.metal} · {design.carat}ct · {design.shape}</p>
              {design.description && <p>{design.description}</p>}
              {meshStats && <p>Mesh: {meshStats.format ?? 'GLB'}{typeof meshStats.vertex_count === 'number' ? ` · ${meshStats.vertex_count} vertices` : ''}{typeof meshStats.face_count === 'number' ? ` · ${meshStats.face_count} faces` : ''}{typeof meshStats.watertight === 'boolean' ? ` · watertight: ${meshStats.watertight ? 'yes' : 'no'}` : ''}</p>}
              {avatarProps && <AvatarPreview avatarProps={avatarProps} avatarOutfit={previewOutfit} height={260} />}
              <div className="ory-editorial-actions">
                <button className="ory-btn" disabled={equipped} onClick={equipDesign}>{equipped ? 'Wearing on your avatar' : 'Wear on shared avatar →'}</button>
                {equipped && candidate && <button className="ory-btn ory-btn--ghost" onClick={() => onClearOutfitSlot?.(candidate.slot)}>Remove</button>}
              </div>
            </>
          ) : <p>Generate a design to preview and wear it here — the same piece appears in your home, the street and multiplayer.</p>}
        </section>
      </div>
    </div>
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
      listLunaMemory({ limit: 20 }).catch(() => null),
    ]).then(([optOut, proactive, memory]) => {
      if (!active) return
      if (optOut) setMemoryOptOut(optOut)
      if (proactive) setSuggestions(proactive.suggestions ?? [])
      if (memory?.memories) setMemories(memory.memories)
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
    <div className="ory-editorial" data-domain="luna">
      <header className="ory-editorial-masthead">
        <div>
          <span className="ory-editorial-kicker">luna-stylist · AI fashion companion</span>
          <h1>A stylist who remembers.</h1>
          <p className="ory-editorial-lede">Chat with Luna for style advice, outfit ideas and honest gap analysis. Personal memory is opt-in and always under your control.</p>
        </div>
        <div className="ory-editorial-meta">
          <strong>Luna</strong>
          <p role="status">Source: {sourceLabel}</p>
          <span>Conversation · Memory · Proactive care</span>
        </div>
      </header>
      <div className="ory-editorial-grid">
        <section className="ory-editorial-panel ory-editorial-panel--wide">
          <h2>Conversation</h2>
          <div className="ory-editorial-inline">
            <input
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && !busy && ask()}
              aria-label="Message for Luna"
              className="ory-editorial-input"
            />
            <select
              aria-label="Luna intent"
              value={intent}
              onChange={e => setIntent(e.target.value)}
              className="ory-editorial-input"
            >
              {(capabilities?.intents ?? ['outfit-help', 'gap-analysis']).map(value => (
                <option key={value} value={value}>{value}</option>
              ))}
            </select>
            <button className="ory-btn" onClick={ask} disabled={busy}>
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
        </section>
      </div>
    </div>
  )
}
