import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js'
import {
  applyObjectTransforms, copySelection, deleteSelection, duplicateSelection, EDITOR_ASSETS,
  groupSelection, makeObject, pasteClipboard, redo, selectObject, setObjectField, toggleLock,
  toggleVisibility, transformSelection, undo, ungroupSelection, type EditorState, type ObjectTransform,
} from '../lib/editor'
import { applyGamepadToCamera, gamepadCameraDelta, readGamepad } from '../lib/input'
import { countersFromInfo, formatStats, PerformanceMonitor, type FrameStats } from '../lib/performance'
import { createAssetMesh, buildVenueScene, type VenueBuild, type VenueBlueprint } from '../lib/venues3d'

export interface VenueEditorProps {
  blueprint: VenueBlueprint
  initial: EditorState
  saving: boolean
  error: string | null
  onSave: (state: EditorState) => void
  onExit: () => void
}

type GizmoMode = 'translate' | 'rotate' | 'scale'

interface DragSnapshot {
  mode: GizmoMode
  primaryId: string
  objects: Record<string, { position: { x: number; y: number; z: number }; rotation: { x: number; y: number; z: number }; scale: { x: number; y: number; z: number } }>
}

const objectRotation = (value: { x: number; y: number; z: number }) => new THREE.Euler(value.x, value.y, value.z)

export function VenueEditor({ blueprint, initial, saving, error, onSave, onExit }: VenueEditorProps) {
  const mountRef = useRef<HTMLDivElement | null>(null)
  const marqueeRef = useRef<HTMLDivElement | null>(null)
  const dragRef = useRef<DragSnapshot | null>(null)
  const editorRef = useRef(initial)
  const [editor, setEditor] = useState<EditorState>(initial)
  const [mode, setMode] = useState<GizmoMode>('translate')
  const [space, setSpace] = useState<'world' | 'local'>('world')
  const [marqueeMode, setMarqueeMode] = useState(false)
  const [stats, setStats] = useState<FrameStats | null>(null)
  const [assetId, setAssetId] = useState<string>(EDITOR_ASSETS[0].id)
  const [confirmExit, setConfirmExit] = useState(false)
  const marqueeModeRef = useRef(false)
  const contextRef = useRef<{
    renderer: THREE.WebGLRenderer
    scene: THREE.Scene
    camera: THREE.PerspectiveCamera
    controls: OrbitControls
    transform: TransformControls
    customGroup: THREE.Group
    helperGroup: THREE.Group
    meshes: Map<string, THREE.Object3D>
  } | null>(null)

  useEffect(() => { editorRef.current = editor }, [editor])
  useEffect(() => { marqueeModeRef.current = marqueeMode }, [marqueeMode])

  const initialJson = useMemo(() => JSON.stringify(initial.objects), [initial])
  const dirty = useMemo(() => JSON.stringify(editor.objects) !== initialJson, [editor.objects, initialJson])
  const primary = editor.objects.find(object => object.id === editor.selection[editor.selection.length - 1]) ?? null

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    let alive = true
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1))
    renderer.setSize(mount.clientWidth || 640, mount.clientHeight || 480)
    renderer.shadowMap.enabled = true
    renderer.outputColorSpace = THREE.SRGBColorSpace
    mount.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x0b0e13)
    scene.fog = new THREE.Fog(0x0b0e13, 34, 80)
    const camera = new THREE.PerspectiveCamera(60, (mount.clientWidth || 640) / (mount.clientHeight || 480), 0.1, 180)
    camera.position.set(8, 9, 14)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(0, 1, 0)
    controls.enableDamping = true
    controls.dampingFactor = 0.09
    controls.maxPolarAngle = Math.PI / 2 - 0.03
    controls.minDistance = 1.5
    controls.maxDistance = 48

    scene.add(new THREE.HemisphereLight(0xf4ead6, 0x2a2a2a, 1.0))
    const sun = new THREE.DirectionalLight(0xfff0d8, 1.7)
    sun.position.set(10, 16, 8)
    sun.castShadow = true
    sun.shadow.mapSize.set(1024, 1024)
    scene.add(sun)

    const grid = new THREE.GridHelper(60, 60, 0x5f6b7a, 0x2a313a)
    grid.position.y = 0.01
    scene.add(grid)
    const axes = new THREE.AxesHelper(2.2)
    axes.position.y = 0.02
    scene.add(axes)

    const base: VenueBuild = buildVenueScene(blueprint)
    scene.add(base.group)
    const customGroup = new THREE.Group()
    customGroup.name = 'editor-objects'
    scene.add(customGroup)
    const helperGroup = new THREE.Group()
    helperGroup.name = 'selection-helpers'
    scene.add(helperGroup)

    const transform = new TransformControls(camera, renderer.domElement)
    transform.setMode('translate')
    transform.setSpace('world')
    transform.setSize(0.85)
    scene.add(transform.getHelper())

    const meshes = new Map<string, THREE.Object3D>()

    const commitGizmo = () => {
      const snapshot = dragRef.current
      dragRef.current = null
      helperGroup.visible = true
      const primaryMesh = snapshot ? meshes.get(snapshot.primaryId) : null
      if (!snapshot || !primaryMesh) return
      const before = snapshot.objects[snapshot.primaryId]
      if (!before) return
      const afterPosition = { x: primaryMesh.position.x, y: primaryMesh.position.y, z: primaryMesh.position.z }
      const afterRotation = { x: primaryMesh.rotation.x, y: primaryMesh.rotation.y, z: primaryMesh.rotation.z }
      const afterScale = { x: primaryMesh.scale.x, y: primaryMesh.scale.y, z: primaryMesh.scale.z }
      const updates: Record<string, ObjectTransform> = {}
      const deltaPosition = new THREE.Vector3(afterPosition.x - before.position.x, afterPosition.y - before.position.y, afterPosition.z - before.position.z)
      const beforeQuat = new THREE.Quaternion().setFromEuler(objectRotation(before.rotation))
      const afterQuat = new THREE.Quaternion().setFromEuler(objectRotation(afterRotation))
      const deltaQuat = afterQuat.clone().multiply(beforeQuat.clone().invert())
      for (const [id, original] of Object.entries(snapshot.objects)) {
        if (snapshot.mode === 'translate') {
          updates[id] = { position: { x: original.position.x + deltaPosition.x, y: original.position.y + deltaPosition.y, z: original.position.z + deltaPosition.z } }
        } else if (snapshot.mode === 'rotate') {
          const offset = new THREE.Vector3(original.position.x - before.position.x, original.position.y - before.position.y, original.position.z - before.position.z).applyQuaternion(deltaQuat)
          const originalQuat = new THREE.Quaternion().setFromEuler(objectRotation(original.rotation))
          const result = deltaQuat.clone().multiply(originalQuat)
          const euler = new THREE.Euler().setFromQuaternion(result)
          updates[id] = {
            position: { x: before.position.x + offset.x, y: before.position.y + offset.y, z: before.position.z + offset.z },
            rotation: { x: euler.x, y: euler.y, z: euler.z },
          }
        } else {
          updates[id] = {
            scale: {
              x: original.scale.x * (afterScale.x / (before.scale.x || 1)),
              y: original.scale.y * (afterScale.y / (before.scale.y || 1)),
              z: original.scale.z * (afterScale.z / (before.scale.z || 1)),
            },
          }
        }
      }
      setEditor(prev => applyObjectTransforms(prev, updates))
    }

    transform.addEventListener('dragging-changed', event => {
      const dragging = Boolean((event as unknown as { value: boolean }).value)
      controls.enabled = !dragging
      if (dragging) {
        const state = editorRef.current
        const primaryId = state.selection[state.selection.length - 1]
        if (!primaryId) return
        const objects: DragSnapshot['objects'] = {}
        for (const id of state.selection) {
          const object = state.objects.find(entry => entry.id === id)
          if (object && !object.locked) objects[id] = { position: { ...object.position }, rotation: { ...object.rotation }, scale: { ...object.scale } }
        }
        dragRef.current = { mode: transform.getMode() as GizmoMode, primaryId, objects }
        helperGroup.visible = false
      } else {
        commitGizmo()
      }
    })

    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    let down: { x: number; y: number } | null = null
    let marquee: { x0: number; y0: number; x1: number; y1: number; additive: boolean } | null = null

    const rectOf = () => renderer.domElement.getBoundingClientRect()

    const beginMarquee = (event: PointerEvent) => {
      const rect = rectOf()
      marquee = {
        x0: event.clientX - rect.left,
        y0: event.clientY - rect.top,
        x1: event.clientX - rect.left,
        y1: event.clientY - rect.top,
        additive: event.shiftKey,
      }
      controls.enabled = false
      renderer.domElement.setPointerCapture(event.pointerId)
      if (marqueeRef.current) {
        marqueeRef.current.style.display = 'block'
        marqueeRef.current.style.left = `${marquee.x0}px`
        marqueeRef.current.style.top = `${marquee.y0}px`
        marqueeRef.current.style.width = '0px'
        marqueeRef.current.style.height = '0px'
      }
    }

    const finishMarquee = () => {
      const region = marquee
      marquee = null
      controls.enabled = true
      if (marqueeRef.current) marqueeRef.current.style.display = 'none'
      if (!region) return
      const rect = rectOf()
      const minX = Math.min(region.x0, region.x1), maxX = Math.max(region.x0, region.x1)
      const minY = Math.min(region.y0, region.y1), maxY = Math.max(region.y0, region.y1)
      if (maxX - minX < 4 && maxY - minY < 4) return
      const selected: string[] = []
      const point = new THREE.Vector3()
      for (const [id, mesh] of meshes) {
        mesh.getWorldPosition(point)
        const projected = point.clone().project(camera)
        if (projected.z < -1 || projected.z > 1) continue
        const x = ((projected.x + 1) / 2) * rect.width
        const y = ((-projected.y + 1) / 2) * rect.height
        if (x >= minX && x <= maxX && y >= minY && y <= maxY) selected.push(id)
      }
      setEditor(prev => ({
        ...prev,
        selection: region.additive ? [...new Set([...prev.selection, ...selected])] : selected,
      }))
    }

    const onPointerDown = (event: PointerEvent) => {
      if (event.button !== 0 || transform.dragging) return
      const wantsMarquee = marqueeModeRef.current || event.shiftKey
      if (wantsMarquee) {
        event.stopPropagation()
        event.preventDefault()
        beginMarquee(event)
        return
      }
      down = { x: event.clientX, y: event.clientY }
    }

    const onPointerMove = (event: PointerEvent) => {
      if (!marquee) return
      const rect = rectOf()
      marquee.x1 = event.clientX - rect.left
      marquee.y1 = event.clientY - rect.top
      if (marqueeRef.current) {
        marqueeRef.current.style.left = `${Math.min(marquee.x0, marquee.x1)}px`
        marqueeRef.current.style.top = `${Math.min(marquee.y0, marquee.y1)}px`
        marqueeRef.current.style.width = `${Math.abs(marquee.x1 - marquee.x0)}px`
        marqueeRef.current.style.height = `${Math.abs(marquee.y1 - marquee.y0)}px`
      }
    }

    const onPointerUp = (event: PointerEvent) => {
      if (marquee) {
        finishMarquee()
        return
      }
      if (!down || event.button !== 0 || transform.dragging) return
      const moved = Math.hypot(event.clientX - down.x, event.clientY - down.y)
      down = null
      if (moved > 6) return
      const rect = rectOf()
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
      const hits = raycaster.intersectObjects([...meshes.values()], true)
      const hit = hits[0]
      if (!hit) {
        setEditor(prev => ({ ...prev, selection: [] }))
        return
      }
      let node: THREE.Object3D | null = hit.object
      while (node && !node.userData.customObjectId) node = node.parent
      const id = node?.userData.customObjectId as string | undefined
      if (!id) return
      setEditor(prev => selectObject(prev, id, event.shiftKey))
    }

    const onKeyDown = (event: KeyboardEvent) => {
      const tag = (event.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if ((event.ctrlKey || event.metaKey) && event.code === 'KeyZ') {
        event.preventDefault()
        setEditor(prev => (event.shiftKey ? redo(prev) : undo(prev)))
      } else if (event.code === 'Delete' || event.code === 'Backspace') {
        event.preventDefault()
        setEditor(prev => deleteSelection(prev))
      }
    }

    renderer.domElement.addEventListener('pointerdown', onPointerDown, { capture: true })
    renderer.domElement.addEventListener('pointermove', onPointerMove)
    renderer.domElement.addEventListener('pointerup', onPointerUp)
    renderer.domElement.addEventListener('pointercancel', onPointerUp)
    window.addEventListener('keydown', onKeyDown)

    const monitor = new PerformanceMonitor()
    let last = performance.now()
    let frames = 0
    renderer.setAnimationLoop(() => {
      const now = performance.now()
      const delta = Math.min(0.1, (now - last) / 1000)
      last = now
      monitor.frame(delta * 1000, countersFromInfo(renderer.info) ?? undefined)
      frames += 1
      if (frames % 45 === 0 && alive) setStats(monitor.stats())
      const pads = typeof navigator !== 'undefined' && navigator.getGamepads ? Array.from(navigator.getGamepads()) : []
      const padState = readGamepad(pads)
      if (padState.connected && !transform.dragging) {
        const intent = gamepadCameraDelta(padState, 4)
        if (intent.forward || intent.strafe || intent.yaw || intent.pitch || intent.zoom) {
          const pose = applyGamepadToCamera(
            { position: camera.position.toArray() as [number, number, number], target: controls.target.toArray() as [number, number, number] },
            intent,
            delta,
          )
          camera.position.set(...pose.position)
          controls.target.set(...pose.target)
        }
      }
      controls.update()
      renderer.render(scene, camera)
    })

    const resize = () => {
      const width = mount.clientWidth || 640
      const height = mount.clientHeight || 480
      renderer.setSize(width, height)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
    }
    const observer = new ResizeObserver(resize)
    observer.observe(mount)

    const context = { renderer, scene, camera, controls, transform, customGroup, helperGroup, meshes }
    contextRef.current = context

    return () => {
      alive = false
      observer.disconnect()
      renderer.setAnimationLoop(null)
      renderer.domElement.removeEventListener('pointerdown', onPointerDown, { capture: true })
      renderer.domElement.removeEventListener('pointermove', onPointerMove)
      renderer.domElement.removeEventListener('pointerup', onPointerUp)
      renderer.domElement.removeEventListener('pointercancel', onPointerUp)
      window.removeEventListener('keydown', onKeyDown)
      transform.detach()
      transform.dispose()
      controls.dispose()
      base.dispose()
      for (const mesh of meshes.values()) {
        customGroup.remove(mesh)
        mesh.traverse(child => {
          const item = child as THREE.Mesh
          if (!item.isMesh) return
          item.geometry?.dispose()
          const materials = Array.isArray(item.material) ? item.material : [item.material]
          materials.forEach(entry => entry?.dispose())
        })
      }
      meshes.clear()
      renderer.dispose()
      contextRef.current = null
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement)
    }
  }, [blueprint])

  useEffect(() => {
    const context = contextRef.current
    if (!context) return
    const { customGroup, meshes, transform, helperGroup } = context
    const ids = new Set(editor.objects.map(object => object.id))
    for (const [id, mesh] of meshes) {
      if (ids.has(id)) continue
      customGroup.remove(mesh)
      meshes.delete(id)
    }
    for (const object of editor.objects) {
      let mesh = meshes.get(object.id)
      if (!mesh) {
        mesh = createAssetMesh(object.assetId)
        mesh.userData.customObjectId = object.id
        customGroup.add(mesh)
        meshes.set(object.id, mesh)
      }
      mesh.position.set(object.position.x, object.position.y, object.position.z)
      mesh.rotation.set(object.rotation.x, object.rotation.y, object.rotation.z)
      mesh.scale.set(object.scale.x, object.scale.y, object.scale.z)
      mesh.visible = object.visible
    }
    for (const child of [...helperGroup.children]) {
      helperGroup.remove(child)
      const helper = child as THREE.BoxHelper
      helper.geometry?.dispose()
      const materials = Array.isArray(helper.material) ? helper.material : [helper.material]
      materials.forEach(entry => entry?.dispose())
    }
    for (const id of editor.selection) {
      const mesh = meshes.get(id)
      if (mesh) helperGroup.add(new THREE.BoxHelper(mesh, 0x7fd1e0))
    }
    const primaryId = editor.selection[editor.selection.length - 1]
    const primaryMesh = primaryId ? meshes.get(primaryId) : null
    const primaryObject = editor.objects.find(object => object.id === primaryId)
    if (primaryMesh && primaryObject && !primaryObject.locked) transform.attach(primaryMesh)
    else transform.detach()
  }, [editor.objects, editor.selection])

  useEffect(() => {
    const transform = contextRef.current?.transform
    if (!transform) return
    transform.setMode(mode)
    transform.setSpace(space)
  }, [mode, space])

  useEffect(() => {
    const transform = contextRef.current?.transform
    if (!transform) return
    transform.setTranslationSnap(editor.grid)
    transform.setRotationSnap(THREE.MathUtils.degToRad(15))
    transform.setScaleSnap(0.1)
  }, [editor.grid])

  const addObject = () => {
    const asset = EDITOR_ASSETS.find(entry => entry.id === assetId)
    if (!asset) return
    const object = makeObject(asset.id, asset.name, { x: editor.objects.length * 0.5, y: 0, z: 0 })
    setEditor(prev => ({ ...prev, objects: [...prev.objects, object], selection: [object.id] }))
  }

  const applyInspector = (field: 'position' | 'rotation' | 'scale', axis: 'x' | 'y' | 'z', value: number) => {
    if (!primary || !Number.isFinite(value)) return
    setEditor(prev => {
      const next = { ...primary[field], [axis]: value }
      return {
        ...prev,
        past: [...prev.past, { objects: prev.objects, groups: prev.groups, selection: prev.selection }].slice(-50),
        future: [],
        objects: prev.objects.map(object => (object.id === primary.id ? { ...object, [field]: next } : object)),
      }
    })
  }

  const selectedCount = editor.selection.length

  return (
    <div className="ory-editor" data-testid="venue-editor">
      <div className="ory-editor-main">
        <div className="ory-editor-toolbar" role="toolbar" aria-label="Editor tools">
          <div className="ory-studio-row">
            <select aria-label="Add asset" value={assetId} onChange={event => setAssetId(event.target.value)}>
              {EDITOR_ASSETS.map(asset => <option key={asset.id} value={asset.id}>{asset.name}</option>)}
            </select>
            <button type="button" className="ory-btn" onClick={addObject}>Add object</button>
          </div>
          <div className="ory-studio-row" role="group" aria-label="Transform mode">
            {(['translate', 'rotate', 'scale'] as const).map(entry => (
              <button key={entry} type="button" className={`ory-btn ory-btn--ghost${mode === entry ? ' active' : ''}`} aria-pressed={mode === entry} onClick={() => setMode(entry)}>
                {entry}
              </button>
            ))}
          </div>
          <div className="ory-studio-row">
            <button type="button" className="ory-btn ory-btn--ghost" aria-pressed={space === 'local'} onClick={() => setSpace(value => (value === 'world' ? 'local' : 'world'))}>
              {space}
            </button>
            <label className="ory-studio-inline">
              Snap
              <input aria-label="Snap grid" type="number" min={0.05} step={0.05} value={editor.grid} onChange={event => setEditor(prev => ({ ...prev, grid: Math.max(0.05, Number(event.target.value) || 0.25) }))} />
            </label>
            <button type="button" className={`ory-btn ory-btn--ghost${marqueeMode ? ' active' : ''}`} aria-pressed={marqueeMode} onClick={() => setMarqueeMode(value => !value)}>
              Marquee
            </button>
          </div>
          <div className="ory-studio-row">
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => undo(prev))} disabled={!editor.past.length}>Undo</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => redo(prev))} disabled={!editor.future.length}>Redo</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => copySelection(prev))}>Copy</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => pasteClipboard(prev))}>Paste</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => duplicateSelection(prev))}>Duplicate</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => groupSelection(prev))}>Group</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => ungroupSelection(prev))}>Ungroup</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => deleteSelection(prev))}>Delete</button>
          </div>
          <div className="ory-studio-row">
            <button type="button" className="ory-btn" disabled={saving} onClick={() => onSave(editor)}>{saving ? 'Saving…' : 'Save venue'}</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => (dirty ? setConfirmExit(true) : onExit())}>Exit editor</button>
            {dirty && <span className="ory-studio-muted" role="status">Unsaved changes</span>}
          </div>
        </div>
        <div className="ory-editor-stage">
          <div ref={mountRef} className="ory-editor-canvas" />
          <div ref={marqueeRef} className="ory-editor-marquee" aria-hidden />
          {stats && <div className="ory-editor-stats" role="status" aria-label="Editor performance">{formatStats(stats)}</div>}
          {error && <p className="ory-editor-error" role="alert">{error}</p>}
        </div>
      </div>
      <aside className="ory-editor-sidebar">
        <section>
          <h2>Scene hierarchy</h2>
          <ul className="ory-editor-hierarchy">
            {editor.objects.map(object => (
              <li key={object.id} className={editor.selection.includes(object.id) ? 'active' : ''}>
                <button type="button" className="ory-editor-hierarchy-name" onClick={event => setEditor(prev => selectObject(prev, object.id, event.shiftKey))}>
                  {object.name}
                </button>
                <button type="button" aria-label={`Toggle visibility of ${object.name}`} onClick={() => setEditor(prev => toggleVisibility(prev, object.id))}>{object.visible ? '◉' : '○'}</button>
                <button type="button" aria-label={`Toggle lock of ${object.name}`} onClick={() => setEditor(prev => toggleLock(prev, object.id))}>{object.locked ? '🔒' : '🔓'}</button>
              </li>
            ))}
            {!editor.objects.length && <li className="ory-studio-muted">Empty scene</li>}
          </ul>
          <p className="ory-studio-muted">{selectedCount} selected</p>
        </section>
        <section>
          <h2>Inspector</h2>
          {primary ? (
            <div className="ory-editor-inspector">
              <label>
                Name
                <input value={primary.name} onChange={event => setEditor(prev => setObjectField(prev, primary.id, 'name', event.target.value))} />
              </label>
              {(['position', 'rotation', 'scale'] as const).map(field => (
                <fieldset key={field}>
                  <legend>{field}</legend>
                  {(['x', 'y', 'z'] as const).map(axis => (
                    <label key={axis}>
                      {axis.toUpperCase()}
                      <input
                        type="number"
                        step={field === 'rotation' ? 0.1 : 0.05}
                        value={Math.round(primary[field][axis] * 1000) / 1000}
                        onChange={event => applyInspector(field, axis, Number(event.target.value))}
                      />
                    </label>
                  ))}
                </fieldset>
              ))}
              <div className="ory-studio-row">
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => transformSelection(prev, 'position', { x: 0.25 }))}>Nudge X</button>
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(prev => transformSelection(prev, 'rotation', { y: 15 }))}>Rotate 15°</button>
              </div>
              <p className="ory-studio-muted">Asset: {primary.assetId}{primary.groupId ? ` · group ${primary.groupId}` : ''}</p>
            </div>
          ) : <p className="ory-studio-muted">Select an object in the viewport or hierarchy.</p>}
        </section>
        <section>
          <h2>Controls</h2>
          <p className="ory-studio-muted">
            Left-drag orbits · right-drag pans · scroll zooms · click selects · Shift-click multi-selects.
            Turn on Marquee (or hold Shift and drag) to rectangle-select. Touch: one finger orbits, two pinch/zoom.
            Gamepad: left stick moves the camera target, right stick orbits, shoulder buttons zoom.
          </p>
        </section>
      </aside>
      {confirmExit && (
        <div className="ory-editor-confirm" role="dialog" aria-label="Discard changes">
          <p>Discard unsaved changes?</p>
          <div className="ory-studio-row">
            <button type="button" className="ory-btn" onClick={onExit}>Discard and exit</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setConfirmExit(false)}>Keep editing</button>
          </div>
        </div>
      )}
    </div>
  )
}
