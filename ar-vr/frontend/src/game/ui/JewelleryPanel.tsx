import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { generateJewelleryMesh, listJewelleryDesigns } from '../net/fashionApi'
import type { LookItem } from '../state/types'

/**
 * Jewellery workshop (Pack 5, F5.7): design-your-own via sliders, parametric
 * 3D mesh from VELARIS, try-on on the avatar. Display only — VELARIS has no
 * authored priced catalogue yet, so nothing here is buyable and no prices
 * are shown (honest by design, per the redesign contract).
 */

const TYPES = ['ring', 'necklace', 'earrings', 'bracelet', 'pendant'] as const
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

export function JewelleryPanel({ onTryPiece }: {
  onTryPiece?: (piece: LookItem) => void
}) {
  const [jewelryType, setJewelryType] = useState<JewelleryType>('ring')
  const [metal, setMetal] = useState(METALS[0])
  const [gemstone, setGemstone] = useState('diamond')
  const [shape, setShape] = useState(SHAPES[0])
  const [carat, setCarat] = useState(1)
  const [meshUrl, setMeshUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [trends, setTrends] = useState<string[]>([])

  useEffect(() => {
    let active = true
    listJewelleryDesigns()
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
  }, [])

  const generate = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await generateJewelleryMesh({ jewelry_type: jewelryType, gemstone, metal, carat, shape })
      if (!result.mesh_url) {
        setError('VELARIS returned no mesh for this design — nothing generated, nothing charged.')
        return
      }
      setMeshUrl(result.mesh_url)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'VELARIS mesh generation is unavailable right now.')
    } finally {
      setBusy(false)
    }
  }

  const slot: LookItem['slot'] = jewelryType === 'pendant' ? 'necklace' : jewelryType
  const tryOn = () => onTryPiece?.({
    slot,
    category: jewelryType,
    item_id: `velaris:${jewelryType}:${metal}:${gemstone}:${shape}`,
    name: `${gemstone} ${jewelryType}`,
    color: GEMS[gemstone] ?? '#e8eef2',
  })

  return (
    <div className="ory-jewellery">
      <p className="ory-lead">Design a piece, turn it in 3D light, then try it on your avatar. This is a display workshop — VELARIS has no priced catalogue yet, so nothing here is for sale.</p>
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
          <button type="button" className="ory-btn ory-btn--ghost" onClick={tryOn}>Try on avatar</button>
        )}
      </div>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {meshUrl
        ? <MeshViewer meshUrl={meshUrl} />
        : <p className="ory-note">Your piece will turn here in the light once generated.</p>}
      {trends.length > 0 && (
        <div>
          <h3 className="ory-mission-season">Trending at VELARIS</h3>
          {trends.map((name, index) => <p key={`${name}-${index}`} className="ory-note">{name}</p>)}
          <p className="ory-note">Trends are inspiration, not shop stock — there is no priced catalogue yet.</p>
        </div>
      )}
    </div>
  )
}
