import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { SavedJewelleryDesign, VelarisPiece } from '../net/fashionApi'
import { useGameRuntime, useGameState } from '../runtime/useGameRuntime'
import { JEWELLERY_SET_TAG, lookFromJewellerySet, setPayloadFromLook } from '../../lib/jewellerySets'
import type { FashionOutfitPreset } from '../net/fashionApi'
import type { LookItem } from '../state/types'

/**
 * VELARIS atelier (Priority 3): the authored, priced jewellery catalogue
 * (buy → owned inventory → wear on the shared avatar), plus the original
 * design-your-own workshop below it. Trends remain inspiration only —
 * they carry no price, stock or ownership and are never sold here.
 */

const TYPES = ['ring', 'necklace', 'earrings', 'bracelet', 'watch', 'pendant'] as const
const METALS = ['yellow gold', 'rose gold', 'white gold', 'silver']
const GEMS: Record<string, string> = {
  diamond: '#e8eef2', ruby: '#9e1b32', sapphire: '#1f3f9e', emerald: '#1f6b4a', pearl: '#f1e6d4',
}
const SHAPES = ['round', 'oval', 'princess', 'emerald']

type JewelleryType = (typeof TYPES)[number]

function MeshViewer({ meshUrl }: { meshUrl: string }) {
  const hostRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const host = hostRef.current
    if (!host || !meshUrl) return
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x14111c)
    const camera = new THREE.PerspectiveCamera(40, 1.6, 0.05, 50)
    const renderer = new THREE.WebGLRenderer({ antialias: true })
    renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2))
    host.appendChild(renderer.domElement)
    const resize = () => {
      const w = Math.max(1, host.clientWidth)
      const h = Math.max(1, host.clientHeight)
      renderer.setSize(w, h, false)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(host)
    scene.add(new THREE.HemisphereLight(0xfff2dd, 0x33262b, 1.4))
    const key = new THREE.DirectionalLight(0xffffff, 2.2)
    key.position.set(2, 3, 3)
    scene.add(key)
    const rim = new THREE.PointLight(0xe08aa8, 6, 8)
    rim.position.set(-2, 1, -2)
    scene.add(rim)

    let group: THREE.Group | null = null
    let disposed = false
    let frame = 0
    new GLTFLoader().loadAsync(meshUrl).then(gltf => {
      if (disposed) return
      group = gltf.scene
      const box = new THREE.Box3().setFromObject(group)
      const centre = box.getCenter(new THREE.Vector3())
      const size = box.getSize(new THREE.Vector3())
      const longest = Math.max(size.x, size.y, size.z, 0.001)
      const scale = 1.5 / longest
      group.scale.setScalar(scale)
      group.position.copy(centre.multiplyScalar(-scale))
      const holder = new THREE.Group()
      holder.add(group)
      scene.add(holder)
      group = holder
      camera.position.set(0, 0.7, 2.6)
      camera.lookAt(0, 0, 0)
    }).catch(() => undefined)

    const animate = () => {
      frame = requestAnimationFrame(animate)
      if (group) group.rotation.y += 0.012
      renderer.render(scene, camera)
    }
    animate()
    return () => {
      disposed = true
      cancelAnimationFrame(frame)
      observer.disconnect()
      renderer.domElement.remove()
      renderer.dispose()
      scene.traverse(obj => {
        const mesh = obj as THREE.Mesh
        mesh.geometry?.dispose()
        const material = mesh.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(material)) material.forEach(m => m.dispose())
        else material?.dispose()
      })
    }
  }, [meshUrl])
  return <div ref={hostRef} className="ory-jewellery-viewer" aria-label="3D jewellery preview" />
}

const CATALOGUE_SLOTS = ['all', 'necklace', 'ring', 'earrings', 'bracelet', 'watch'] as const

function cataloguePieceToLookItem(piece: VelarisPiece): LookItem {
  const slot = (CATALOGUE_SLOTS as readonly string[]).includes(piece.slot)
    ? piece.slot as LookItem['slot'] : 'necklace'
  return {
    slot,
    category: piece.subcategory || slot,
    item_id: piece.id,
    name: piece.name,
    color: GEMS[piece.gemstone ?? ''] ?? piece.colors?.[0] ?? '#C9A24A',
    image_url: piece.image || undefined,
    source: 'velaris',
    metadata: {
      mall_product_id: piece.id,
      metal: piece.metal ?? null,
      gemstone: piece.gemstone ?? null,
      carat: piece.carat ?? null,
      shape: piece.shape ?? null,
      collection: piece.collection ?? null,
    },
  }
}

function CatalogueSection({ onTryPiece, onWearPiece, walletCredits, onBought }: {
  onTryPiece?: (piece: LookItem) => void
  onWearPiece?: (piece: LookItem) => void
  walletCredits?: number
  onBought?: () => void
}) {
  const runtime = useGameRuntime()
  const inventory = useGameState().inventory
  const [slot, setSlot] = useState<string>('all')
  const pieces: VelarisPiece[] = inventory.velaris && inventory.velarisSlot === slot ? (inventory.velaris.pieces ?? []) : []
  const loading = inventory.velarisLoading
  const error = inventory.velarisError
  const [message, setMessage] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)

  useEffect(() => {
    void runtime.services.velaris.loadCatalogue(slot)
  }, [slot, runtime])

  const buy = async (piece: VelarisPiece) => {
    setBusyId(piece.id)
    setMessage('')
    try {
      const result = await runtime.services.velaris.buyPiece(piece.id)
      setMessage(result.replayed
        ? `${piece.name} was already yours — nothing was charged twice.`
        : `${piece.name} bought. It is in your wardrobe inventory — wear it from here or the wardrobe.`)
      onBought?.()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'That purchase could not be completed. Nothing was charged.')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section aria-label="VELARIS catalogue">
      <p className="ory-lead">
        The VELARIS catalogue — authored pieces with prices in ORV. Buying puts a piece
        in your wardrobe inventory; wearing it puts it on your shared avatar everywhere.
        {typeof walletCredits === 'number' && <> You have ⛁ {walletCredits}.</>}
      </p>
      <div className="ory-chip-row ory-filter-row">
        {CATALOGUE_SLOTS.map(s => (
          <button key={s} type="button" className={slot === s ? 'active' : ''} onClick={() => setSlot(s)}>
            {s === 'all' ? 'All' : s}
          </button>
        ))}
      </div>
      {loading && <p className="ory-note">Opening the cases…</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {message && <p className="ory-shop-message" role="status">{message}</p>}
      {!loading && !error && pieces.length === 0 && (
        <p className="ory-note">No pieces in this case yet.</p>
      )}
      <div className="ory-shop-grid">
        {pieces.map(piece => {
          const soldOut = piece.available_stock < 1 && !piece.owned
          const affordable = typeof walletCredits !== 'number' || walletCredits >= piece.price
          const design = [
            piece.metal, piece.gemstone, piece.carat ? `${piece.carat} ct` : null, piece.shape,
          ].filter(Boolean).join(' · ')
          return (
            <article key={piece.id} className={`ory-shop-card${piece.owned ? ' owned' : ''}`}>
              <div className="ory-shop-copy">
                <small>{piece.collection ?? 'VELARIS Atelier'} · {piece.slot}</small>
                <h3>{piece.name}</h3>
                <p>{piece.description}</p>
                {design && <p className="ory-note">{design}</p>}
                <div className="ory-shop-buy">
                  <strong>⛁ {piece.price}</strong>
                  <small>{piece.owned ? `Owned ×${piece.owned_qty}` : soldOut ? 'Sold out' : `${piece.available_stock} in the case`}</small>
                </div>
                <div className="ory-row">
                  <button type="button" className="ory-btn ory-btn--ghost"
                    onClick={() => onTryPiece?.(cataloguePieceToLookItem(piece))}>
                    Try on
                  </button>
                  {piece.owned ? (
                    <button type="button" className="ory-btn ory-btn--primary"
                      onClick={() => onWearPiece?.(cataloguePieceToLookItem(piece))}>
                      Wear piece
                    </button>
                  ) : (
                    <button type="button" className="ory-btn ory-btn--primary"
                      disabled={soldOut || !affordable || busyId !== null}
                      onClick={() => void buy(piece)}>
                      {busyId === piece.id ? 'Buying…' : soldOut ? 'Sold out' : !affordable ? 'Need credits' : 'Buy'}
                    </button>
                  )}
                </div>
              </div>
            </article>
          )
        })}
      </div>
    </section>
  )
}

export function JewelleryPanel({ onTryPiece, onWearPiece, walletCredits, onBought }: {
  onTryPiece?: (piece: LookItem) => void
  onWearPiece?: (piece: LookItem) => void
  walletCredits?: number
  onBought?: () => void
}) {
  const [jewelryType, setJewelryType] = useState<JewelleryType>('ring')
  const [metal, setMetal] = useState(METALS[0])
  const [gemstone, setGemstone] = useState('diamond')
  const [shape, setShape] = useState(SHAPES[0])
  const [carat, setCarat] = useState(1)
  const [meshUrl, setMeshUrl] = useState('')
  const [meshAssetUrl, setMeshAssetUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [trends, setTrends] = useState<string[]>([])
  const [savedDesigns, setSavedDesigns] = useState<SavedJewelleryDesign[]>([])
  const [sets, setSets] = useState<FashionOutfitPreset[]>([])
  const [setName, setSetName] = useState('')
  const [setMessage, setSetMessage] = useState('')

  const runtime = useGameRuntime()
  const loadSavedDesigns = () => runtime.services.velaris.listSavedDesigns()
    .then(setSavedDesigns)
    .catch(() => undefined)
  const loadSets = () => runtime.gateway.fashion.listOutfits({ tag: JEWELLERY_SET_TAG })
    .then(setSets)
    .catch(() => undefined)
  useEffect(() => { void loadSavedDesigns() }, [runtime])
  useEffect(() => { void loadSets() }, [runtime])
  useEffect(() => {
    let active = true
    runtime.services.velaris.listDesigns()
      .then(data => {
        if (!active) return
        const record = (data ?? {}) as Record<string, unknown>
        const list = (record.designs ?? record.trends ?? record.items ?? data) as unknown[]
        if (Array.isArray(list)) {
          setTrends(list.slice(0, 6).map(entry => {
            const e = (entry ?? {}) as Record<string, unknown>
            return String(e.name ?? e.title ?? e.type ?? e.style ?? 'VELARIS piece')
          }))
        }
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [runtime])

  const generate = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await runtime.services.velaris.generateMesh({ jewelry_type: jewelryType, gemstone, metal, carat, shape })
      if (!result.mesh_url) {
        setError('VELARIS returned no mesh for this design — nothing generated, nothing charged.')
        return
      }
      setMeshUrl(result.mesh_url)
      setMeshAssetUrl(result.mesh_asset_url || '')
      // The gateway persisted this design (design_id in the result) — refresh
      // "my designs" so it can be worn/regenerated later.
      void loadSavedDesigns()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'VELARIS mesh generation is unavailable right now.')
    } finally {
      setBusy(false)
    }
  }

  const slot: LookItem['slot'] = jewelryType === 'pendant' ? 'necklace' : jewelryType
  const designItem = (overrides: Partial<LookItem> = {}): LookItem => ({
    slot,
    category: jewelryType,
    item_id: `velaris:${jewelryType}:${metal}:${gemstone}:${shape}`,
    name: `${gemstone} ${jewelryType}`,
    color: GEMS[gemstone] ?? '#e8eef2',
    // The signed GLB reference goes on the shared avatar (fitted by slot) so
    // the real VELARIS mesh survives reloads; the preview still uses mesh_url.
    asset_url: meshAssetUrl || meshUrl || undefined,
    source: 'velaris',
    metadata: { metal, gemstone, shape, carat },
    ...overrides,
  })
  const tryOn = () => onTryPiece?.(designItem())
  // Wearing a workshop design saves it to the shared outfit with the signed
  // GLB reference when the gateway issued one (otherwise the fitted
  // parametric piece carries the saved design).
  const wearCurrent = () => onWearPiece?.(designItem())
  const wearSaved = async (design: SavedJewelleryDesign) => {
    const type = (TYPES as readonly string[]).includes(design.jewelry_type ?? '')
      ? design.jewelry_type as JewelleryType
      : 'ring'
    const gem = design.gemstone ?? 'diamond'
    const met = design.metal ?? METALS[0]
    const shp = design.shape ?? SHAPES[0]
    const crt = typeof design.carat === 'number' && design.carat > 0 ? design.carat : 1
    setJewelryType(type)
    setGemstone(gem)
    setMetal(met)
    setShape(shp)
    setCarat(crt)
    setBusy(true)
    setError('')
    try {
      const result = await runtime.services.velaris.generateMesh({ jewelry_type: type, gemstone: gem, metal: met, carat: crt, shape: shp })
      if (result.mesh_url) setMeshUrl(result.mesh_url)
      setMeshAssetUrl(result.mesh_asset_url || '')
      onWearPiece?.({
        slot: type === 'pendant' ? 'necklace' : type,
        category: type,
        item_id: `velaris:${type}:${met}:${gem}:${shp}`,
        name: `${gem} ${type} (your design)`,
        color: GEMS[gem] ?? '#e8eef2',
        asset_url: result.mesh_asset_url || undefined,
        source: 'velaris',
        metadata: { metal: met, gemstone: gem, shape: shp, carat: crt, design_id: design.design_id, design_source: 'saved-workshop' },
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That saved design could not be regenerated right now.')
    } finally {
      setBusy(false)
    }
  }

  const saveSet = async () => {
    const outfit = runtime.getState().outfit
    const payload = setPayloadFromLook(outfit.previewLook ?? outfit.look, setName)
    if (!payload) {
      setSetMessage('Wear or preview at least one jewellery piece and give the set a name.')
      return
    }
    try {
      await runtime.gateway.fashion.saveOutfit(payload)
      setSetName('')
      setSetMessage('Jewellery set saved.')
      loadSets()
    } catch (err) {
      setSetMessage(err instanceof Error ? err.message : 'The set could not be saved.')
    }
  }

  const applySet = async (saved: FashionOutfitPreset) => {
    const worn = await runtime.wearFromWardrobe(lookFromJewellerySet(saved, runtime.getState().outfit.look))
    if (worn) setSetMessage(`Wearing ${saved.name}.`)
  }

  const removeSet = async (saved: FashionOutfitPreset) => {
    await runtime.gateway.fashion.deleteOutfit(saved.outfit_id).catch(() => undefined)
    loadSets()
  }

  return (
    <div className="ory-jewellery">
      <CatalogueSection
        onTryPiece={onTryPiece}
        onWearPiece={onWearPiece}
        walletCredits={walletCredits}
        onBought={onBought}
      />
      <h3 className="ory-mission-season">Jewellery sets</h3>
      <p className="ory-lead">Combine pieces across slots and keep the combination: a set is saved as a tagged outfit preset and can be worn again in one tap.</p>
      <div className="ory-row">
        <input value={setName} maxLength={80} placeholder="Set name (e.g. Evening sparkle)" aria-label="Jewellery set name" onChange={event => setSetName(event.target.value)} />
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void saveSet()}>Save current jewellery</button>
      </div>
      {setMessage && <p className="ory-note" role="status">{setMessage}</p>}
      {sets.length > 0 && (
        <div className="ory-chip-row">
          {sets.map(saved => (
            <span key={saved.outfit_id} className="ory-row">
              <button type="button" onClick={() => void applySet(saved)}>{saved.name}</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label={`Delete ${saved.name}`} onClick={() => void removeSet(saved)}>×</button>
            </span>
          ))}
        </div>
      )}
      <h3 className="ory-mission-season">Design workshop</h3>
      <p className="ory-lead">Design a piece of your own, turn it in 3D light, then try it on your avatar or wear it. Every generated design saves to “my designs” below — catalogue pieces above are the priced shop stock.</p>
      <fieldset>
        <legend>Piece</legend>
        <div className="ory-chip-row">
          {TYPES.map(type => (
            <button key={type} type="button" className={jewelryType === type ? 'active' : ''}
              onClick={() => setJewelryType(type)}>{type}</button>
          ))}
        </div>
      </fieldset>
      <label className="ory-settings-row">
        <span>Metal</span>
        <select value={metal} onChange={event => setMetal(event.target.value)} aria-label="Metal">
          {METALS.map(m => <option key={m} value={m}>{m}</option>)}
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Gemstone</span>
        <select value={gemstone} onChange={event => setGemstone(event.target.value)} aria-label="Gemstone">
          {Object.keys(GEMS).map(g => <option key={g} value={g}>{g}</option>)}
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Shape</span>
        <select value={shape} onChange={event => setShape(event.target.value)} aria-label="Shape">
          {SHAPES.map(s => <option key={s} value={s}>{s}</option>)}
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Carat · {carat.toFixed(2)}</span>
        <input type="range" min={0.25} max={3} step={0.25} value={carat}
          aria-label="Carat"
          onChange={event => setCarat(Number(event.target.value))} />
      </label>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void generate()}>
          {busy ? 'Casting…' : 'Generate 3D piece'}
        </button>
        {meshUrl && (
          <>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={tryOn}>Try on avatar</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={wearCurrent}>Wear this design</button>
          </>
        )}
      </div>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {meshUrl
        ? <MeshViewer meshUrl={meshUrl} />
        : <p className="ory-note">Your piece will turn here in the light once generated.</p>}
      {savedDesigns.length > 0 && (
        <div>
          <h3 className="ory-mission-season">My saved designs</h3>
          {savedDesigns.slice(0, 8).map(design => (
            <div key={design.design_id} className="ory-event-card">
              <strong>{design.gemstone ?? 'stone'} {design.jewelry_type ?? 'piece'}</strong>
              <p className="ory-note">
                {design.metal ?? ''} · {design.shape ?? ''} · {design.carat ?? '1.00'}ct
                {design.times_generated > 1 ? ` · generated ×${design.times_generated}` : ''}
              </p>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void wearSaved(design)} aria-label={`Wear your saved ${design.gemstone ?? ''} ${design.jewelry_type ?? 'design'}`}>
                Wear this design
              </button>
            </div>
          ))}
        </div>
      )}
      {trends.length > 0 && (
        <div>
          <h3 className="ory-mission-season">Trending at VELARIS</h3>
          {trends.map((name, index) => <p key={`${name}-${index}`} className="ory-note">{name}</p>)}
          <p className="ory-note">Trends are inspiration, not shop stock — the priced catalogue is above.</p>
        </div>
      )}
    </div>
  )
}
