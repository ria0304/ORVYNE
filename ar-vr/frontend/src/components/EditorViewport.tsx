/**
import { loadWorldSettings } from '../hooks/useHUD'
 * Live Three.js viewport for the ORVYNE world editor.
 *
 * It renders the exact `EditorState` document the Studio edits: asset meshes,
 * grid, selection outlines and translate/rotate/scale gizmos. Picking writes
 * back through `onSelect`; a finished gizmo drag is committed once through
 * `onTransform` so the editor core owns undo/redo and the document format.
 *
 * When a venue blueprint is supplied the venue architecture is rendered as
 * non-selectable context, so the same viewport edits a venue overlay and the
 * Studio scene. Rendering is instrumented with real frame-time and renderer
 * counters, and gamepad/touch camera input is supported.
 */
import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js'
import { createAssetMesh, buildVenueScene, type VenueBlueprint, type VenueBuild } from '../lib/venues3d'
import { disposeObject } from '../lib/scene'
import { applyGamepadToCamera, gamepadCameraDelta, readGamepad } from '../lib/input'
import { countersFromInfo, formatStats, PerformanceMonitor, type FrameStats } from '../lib/performance'
import type { EditorState, ObjectTransform } from '../lib/editor'

export type GizmoMode = 'translate' | 'rotate' | 'scale'

/** Another editor's live presence, drawn as a coloured marker in the viewport. */
export interface ViewportCollaborator {
  user_id: string
  label: string
  color: string
  cursor: { x: number; y: number; z: number }
}

export interface EditorViewportProps {
  state: EditorState
  gizmo: GizmoMode
  /** Gizmo orientation: world axes or the selected object's local axes. */
  space?: 'world' | 'local'
  onSelect(id: string, additive: boolean): void
  onTransform(transforms: Record<string, ObjectTransform>): void
  /** Pointer position projected onto the ground plane, for live collaborator cursors. */
  onPointerMove?(position: { x: number; y: number; z: number } | null): void
  /** In-progress gizmo transforms, so collaborators see a drag as it happens. */
  onLiveTransform?(transforms: Record<string, ObjectTransform>): void
  /** Replace the whole selection from a marquee rectangle. */
  onMarqueeSelect?(ids: string[], additive: boolean): void
  onClearSelection?(): void
  /** Render a venue interior as non-selectable editing context. */
  venue?: VenueBlueprint
  /** Keep marquee mode active for touch users (Shift also works with a mouse). */
  marqueeMode?: boolean
  /** Live collaborators; their cursors are drawn as coloured markers. */
  collaborators?: readonly ViewportCollaborator[]
  className?: string
}

interface Engine {
  scene: THREE.Scene
  camera: THREE.PerspectiveCamera
  renderer: THREE.WebGLRenderer
  controls: OrbitControls
  gizmo: TransformControls
  grid: THREE.GridHelper
  meshes: Map<string, THREE.Object3D>
  outlines: Map<string, THREE.BoxHelper>
  frame: number
  venueBuild: VenueBuild | null
}

const SELECTION_COLOR = 0xffd166

export function EditorViewport({ state, gizmo, space = 'world', onSelect, onTransform, onPointerMove, onLiveTransform, onMarqueeSelect, onClearSelection, venue, marqueeMode, collaborators, className }: EditorViewportProps) {
  const mountRef = useRef<HTMLDivElement | null>(null)
  const marqueeRef = useRef<HTMLDivElement | null>(null)
  const engineRef = useRef<Engine | null>(null)
  const stateRef = useRef(state)
  const callbacksRef = useRef({ onSelect, onTransform, onPointerMove, onLiveTransform, onMarqueeSelect, onClearSelection })
  const marqueeModeRef = useRef(Boolean(marqueeMode))
  const dragStartRef = useRef<Map<string, ObjectTransform> | null>(null)
  const lastLiveEmitRef = useRef(0)
  const [stats, setStats] = useState<FrameStats | null>(null)
  stateRef.current = state
  callbacksRef.current = { onSelect, onTransform, onPointerMove, onLiveTransform, onMarqueeSelect, onClearSelection }
  marqueeModeRef.current = Boolean(marqueeMode)

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    let alive = true
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x11121a)
    scene.fog = new THREE.Fog(0x11121a, 22, 55)

    const camera = new THREE.PerspectiveCamera(55, Math.max(1, mount.clientWidth) / Math.max(1, mount.clientHeight), 0.1, 200)
    camera.position.set(6, 5, 8)

    const quality = loadWorldSettings().graphicsQuality
    const renderer = new THREE.WebGLRenderer({ antialias: quality !== 'low', alpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, quality === 'high' ? 2 : quality === 'balanced' ? 1.5 : 1))
    renderer.setSize(Math.max(1, mount.clientWidth), Math.max(1, mount.clientHeight))
    renderer.shadowMap.enabled = quality !== 'low'
    renderer.shadowMap.type = quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
    mount.appendChild(renderer.domElement)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(0, 1, 0)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.maxPolarAngle = Math.PI * 0.49
    controls.minDistance = 2
    controls.maxDistance = 40
    controls.update()

    const hemi = new THREE.HemisphereLight(0xcfd8ff, 0x1a1a26, 1.1)
    const sun = new THREE.DirectionalLight(0xfff2dd, 2.2)
    sun.position.set(8, 12, 6)
    sun.castShadow = true
    sun.shadow.mapSize.set(1024, 1024)
    sun.shadow.camera.left = -18
    sun.shadow.camera.right = 18
    sun.shadow.camera.top = 18
    sun.shadow.camera.bottom = -18
    scene.add(hemi, sun)

    const ground = new THREE.Mesh(
      new THREE.PlaneGeometry(60, 60),
      new THREE.MeshStandardMaterial({ color: 0x1b1d28, roughness: 0.95, metalness: 0.05 }),
    )
    ground.rotation.x = -Math.PI / 2
    ground.receiveShadow = true
    ground.name = 'editor-ground'
    scene.add(ground)

    const grid = new THREE.GridHelper(40, 160, 0x4b4f6b, 0x272a3a)
    grid.position.y = 0.002
    scene.add(grid)

    let venueBuild: VenueBuild | null = null
    if (venue) {
      venueBuild = buildVenueScene(venue)
      scene.add(venueBuild.group)
      ground.visible = false
      grid.position.y = 0.012
    }

    const gizmoControl = new TransformControls(camera, renderer.domElement)
    gizmoControl.setSize(0.9)
    scene.add(gizmoControl.getHelper())

    const engine: Engine = { scene, camera, renderer, controls, gizmo: gizmoControl, grid, meshes: new Map(), outlines: new Map(), frame: 0, venueBuild }
    engineRef.current = engine

    let pointerDown: { x: number; y: number } | null = null
    let marquee: { x0: number; y0: number; x1: number; y1: number; additive: boolean } | null = null
    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()

    const objectIdAt = (target: THREE.Object3D | null): string | null => {
      let node: THREE.Object3D | null = target
      while (node) {
        const id = node.userData?.editorObjectId
        if (typeof id === 'string') return id
        node = node.parent
      }
      return null
    }

    const onPointerDown = (event: PointerEvent) => {
      if (event.button !== 0 || gizmoControl.dragging) return
      if (marqueeModeRef.current || event.shiftKey) {
        event.stopPropagation()
        event.preventDefault()
        const rect = renderer.domElement.getBoundingClientRect()
        marquee = {
          x0: event.clientX - rect.left, y0: event.clientY - rect.top,
          x1: event.clientX - rect.left, y1: event.clientY - rect.top,
          additive: event.shiftKey,
        }
        controls.enabled = false
        renderer.domElement.setPointerCapture(event.pointerId)
        const overlay = marqueeRef.current
        if (overlay) {
          overlay.style.display = 'block'
          overlay.style.left = `${marquee.x0}px`
          overlay.style.top = `${marquee.y0}px`
          overlay.style.width = '0px'
          overlay.style.height = '0px'
        }
        return
      }
      pointerDown = { x: event.clientX, y: event.clientY }
    }

    const onPointerMove = (event: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect()
      if (callbacksRef.current.onPointerMove) {
        pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1)
        raycaster.setFromCamera(pointer, camera)
        const hit = new THREE.Vector3()
        const ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
        callbacksRef.current.onPointerMove(raycaster.ray.intersectPlane(ground, hit) ? { x: hit.x, y: hit.y, z: hit.z } : null)
      }
      if (!marquee) return
      marquee.x1 = event.clientX - rect.left
      marquee.y1 = event.clientY - rect.top
      const overlay = marqueeRef.current
      if (overlay) {
        overlay.style.left = `${Math.min(marquee.x0, marquee.x1)}px`
        overlay.style.top = `${Math.min(marquee.y0, marquee.y1)}px`
        overlay.style.width = `${Math.abs(marquee.x1 - marquee.x0)}px`
        overlay.style.height = `${Math.abs(marquee.y1 - marquee.y0)}px`
      }
    }

    const finishMarquee = () => {
      const region = marquee
      marquee = null
      controls.enabled = true
      if (marqueeRef.current) marqueeRef.current.style.display = 'none'
      if (!region) return
      const rect = renderer.domElement.getBoundingClientRect()
      const minX = Math.min(region.x0, region.x1), maxX = Math.max(region.x0, region.x1)
      const minY = Math.min(region.y0, region.y1), maxY = Math.max(region.y0, region.y1)
      if (maxX - minX < 4 && maxY - minY < 4) return
      const selected: string[] = []
      const point = new THREE.Vector3()
      for (const [id, mesh] of engine.meshes) {
        if (!mesh.visible) continue
        mesh.getWorldPosition(point)
        const projected = point.clone().project(camera)
        if (projected.z < -1 || projected.z > 1) continue
        const x = ((projected.x + 1) / 2) * rect.width
        const y = ((-projected.y + 1) / 2) * rect.height
        if (x >= minX && x <= maxX && y >= minY && y <= maxY) selected.push(id)
      }
      if (callbacksRef.current.onMarqueeSelect) callbacksRef.current.onMarqueeSelect(selected, region.additive)
      else {
        callbacksRef.current.onClearSelection?.()
        for (const id of selected) callbacksRef.current.onSelect(id, true)
      }
    }

    const onPointerUp = (event: PointerEvent) => {
      if (marquee) {
        finishMarquee()
        return
      }
      if (!pointerDown || event.button !== 0 || gizmoControl.dragging) { pointerDown = null; return }
      const moved = Math.hypot(event.clientX - pointerDown.x, event.clientY - pointerDown.y)
      pointerDown = null
      if (moved > 5) return
      const rect = renderer.domElement.getBoundingClientRect()
      pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1)
      raycaster.setFromCamera(pointer, camera)
      const targets = [...engine.meshes.values()].filter(mesh => mesh.visible)
      const [hit] = raycaster.intersectObjects(targets, true)
      const id = objectIdAt(hit?.object ?? null)
      if (id) callbacksRef.current.onSelect(id, event.shiftKey)
      else callbacksRef.current.onClearSelection?.()
    }
    renderer.domElement.addEventListener('pointerdown', onPointerDown, { capture: true })
    renderer.domElement.addEventListener('pointermove', onPointerMove)
    renderer.domElement.addEventListener('pointerup', onPointerUp)
    renderer.domElement.addEventListener('pointercancel', onPointerUp)

    gizmoControl.addEventListener('dragging-changed', (event: { value?: unknown }) => {
      controls.enabled = !event.value
    })
    gizmoControl.addEventListener('mouseDown', () => {
      const attached = gizmoControl.object
      if (!attached) return
      const current = stateRef.current
      const selected = new Map<string, ObjectTransform>()
      for (const object of current.objects) {
        if (!current.selection.includes(object.id)) continue
        selected.set(object.id, {
          position: { ...object.position },
          rotation: { ...object.rotation },
          scale: { ...object.scale },
        })
      }
      dragStartRef.current = selected
    })
    const gizmoTransforms = (): Record<string, ObjectTransform> | null => {
      const attached = gizmoControl.object
      const start = dragStartRef.current
      if (!attached || !start) return null
      const id = attached.userData?.editorObjectId as string | undefined
      const before = id ? start.get(id) : undefined
      if (!id || !before) return null
      const mode = gizmoControl.getMode()
      const transforms: Record<string, ObjectTransform> = {}
      if (mode === 'translate') {
        const delta = attached.position.clone()
        const origin = new THREE.Vector3(before.position?.x ?? 0, before.position?.y ?? 0, before.position?.z ?? 0)
        const shift = delta.sub(origin)
        for (const [objectId, snapshot] of start) {
          transforms[objectId] = {
            position: {
              x: (snapshot.position?.x ?? 0) + shift.x,
              y: (snapshot.position?.y ?? 0) + shift.y,
              z: (snapshot.position?.z ?? 0) + shift.z,
            },
          }
        }
      } else if (mode === 'rotate') {
        const shift = attached.rotation.y - (before.rotation?.y ?? 0)
        for (const [objectId, snapshot] of start) {
          transforms[objectId] = {
            rotation: {
              x: snapshot.rotation?.x ?? 0,
              y: (snapshot.rotation?.y ?? 0) + shift,
              z: snapshot.rotation?.z ?? 0,
            },
          }
        }
      } else {
        const divisor = new THREE.Vector3(before.scale?.x ?? 1, before.scale?.y ?? 1, before.scale?.z ?? 1)
        const ratio = attached.scale.clone().divide(divisor)
        for (const [objectId, snapshot] of start) {
          transforms[objectId] = {
            scale: {
              x: Math.max(0.05, (snapshot.scale?.x ?? 1) * ratio.x),
              y: Math.max(0.05, (snapshot.scale?.y ?? 1) * ratio.y),
              z: Math.max(0.05, (snapshot.scale?.z ?? 1) * ratio.z),
            },
          }
        }
      }
      return transforms
    }
    gizmoControl.addEventListener('objectChange', () => {
      if (!gizmoControl.dragging || !callbacksRef.current.onLiveTransform) return
      const now = performance.now()
      if (now - lastLiveEmitRef.current < 50) return
      lastLiveEmitRef.current = now
      const transforms = gizmoTransforms()
      if (transforms) callbacksRef.current.onLiveTransform(transforms)
    })
    gizmoControl.addEventListener('mouseUp', () => {
      const transforms = gizmoTransforms()
      dragStartRef.current = null
      if (transforms) callbacksRef.current.onTransform(transforms)
    })

    const resize = () => {
      const width = Math.max(1, mount.clientWidth)
      const height = Math.max(1, mount.clientHeight)
      camera.aspect = width / height
      camera.updateProjectionMatrix()
      renderer.setSize(width, height)
    }
    const observer = new ResizeObserver(resize)
    observer.observe(mount)

    const monitor = new PerformanceMonitor()
    let last = performance.now()
    let frames = 0
    const loop = () => {
      engine.frame = requestAnimationFrame(loop)
      const now = performance.now()
      const delta = Math.min(0.1, (now - last) / 1000)
      last = now
      monitor.frame(delta * 1000, countersFromInfo(renderer.info) ?? undefined)
      frames += 1
      if (frames % 45 === 0 && alive) setStats(monitor.stats())

      const pads = typeof navigator !== 'undefined' && navigator.getGamepads ? Array.from(navigator.getGamepads()) : []
      const padState = readGamepad(pads)
      if (padState.connected && !gizmoControl.dragging) {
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
    }
    loop()

    return () => {
      alive = false
      cancelAnimationFrame(engine.frame)
      observer.disconnect()
      renderer.domElement.removeEventListener('pointerdown', onPointerDown, { capture: true })
      renderer.domElement.removeEventListener('pointermove', onPointerMove)
      renderer.domElement.removeEventListener('pointerup', onPointerUp)
      renderer.domElement.removeEventListener('pointercancel', onPointerUp)
      gizmoControl.detach()
      gizmoControl.dispose()
      controls.dispose()
      for (const mesh of engine.meshes.values()) disposeObject(mesh)
      engine.meshes.clear()
      for (const outline of engine.outlines.values()) {
        outline.geometry.dispose()
        ;(outline.material as THREE.Material).dispose()
        scene.remove(outline)
      }
      engine.outlines.clear()
      venueBuild?.dispose()
      ground.geometry.dispose()
      ;(ground.material as THREE.Material).dispose()
      grid.geometry.dispose()
      const gridMaterials = Array.isArray(grid.material) ? grid.material : [grid.material]
      gridMaterials.forEach(entry => entry.dispose())
      renderer.dispose()
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement)
      engineRef.current = null
    }
  }, [venue])

  // Collaborator cursors: a small coloured cone above a ring at each peer's
  // position, kept in one group so it can be updated without touching the scene.
  useEffect(() => {
    const engine = engineRef.current
    if (!engine) return
    const group = new THREE.Group()
    group.name = 'collaborator-cursors'
    for (const collaborator of collaborators ?? []) {
      const color = new THREE.Color(collaborator.color)
      const marker = new THREE.Group()
      marker.name = `collaborator:${collaborator.user_id}`
      marker.position.set(collaborator.cursor.x, collaborator.cursor.y, collaborator.cursor.z)
      const cone = new THREE.Mesh(new THREE.ConeGeometry(0.12, 0.34, 10), new THREE.MeshBasicMaterial({ color }))
      cone.rotation.x = Math.PI
      cone.position.y = 1.5
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.22, 0.32, 20), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, transparent: true, opacity: 0.8 }))
      ring.rotation.x = -Math.PI / 2
      ring.position.y = 0.03
      marker.add(cone, ring)
      group.add(marker)
    }
    engine.scene.add(group)
    return () => {
      engine.scene.remove(group)
      group.traverse(child => {
        const mesh = child as THREE.Mesh
        mesh.geometry?.dispose()
        const material = mesh.material as THREE.Material | THREE.Material[] | undefined
        if (Array.isArray(material)) material.forEach(entry => entry.dispose())
        else material?.dispose()
      })
    }
  }, [collaborators])

  useEffect(() => {
    const engine = engineRef.current
    if (!engine) return
    const seen = new Set<string>()
    for (const object of state.objects) {
      seen.add(object.id)
      let mesh = engine.meshes.get(object.id)
      if (mesh && mesh.userData.editorAssetId !== object.assetId) {
        engine.scene.remove(mesh)
        disposeObject(mesh)
        engine.meshes.delete(object.id)
        mesh = undefined
      }
      if (!mesh) {
        mesh = createAssetMesh(object.assetId)
        mesh.userData.editorObjectId = object.id
        mesh.userData.editorAssetId = object.assetId
        mesh.traverse(child => {
          const entry = child as THREE.Mesh
          if (entry.isMesh) { entry.castShadow = true; entry.receiveShadow = true }
        })
        engine.scene.add(mesh)
        engine.meshes.set(object.id, mesh)
      }
      mesh.position.set(object.position.x, object.position.y, object.position.z)
      mesh.rotation.set(object.rotation.x, object.rotation.y, object.rotation.z)
      mesh.scale.set(object.scale.x, object.scale.y, object.scale.z)
      mesh.visible = object.visible
    }
    for (const [id, mesh] of engine.meshes) {
      if (seen.has(id)) continue
      engine.scene.remove(mesh)
      disposeObject(mesh)
      engine.meshes.delete(id)
    }
  }, [state.objects, state.preview, state.selection])

  useEffect(() => {
    const engine = engineRef.current
    if (!engine) return
    for (const outline of engine.outlines.values()) {
      engine.scene.remove(outline)
      outline.geometry.dispose()
      ;(outline.material as THREE.Material).dispose()
    }
    engine.outlines.clear()
    engine.gizmo.detach()
    engine.grid.visible = !state.preview

    if (!state.preview) {
      for (const id of state.selection) {
        const mesh = engine.meshes.get(id)
        if (!mesh) continue
        const outline = new THREE.BoxHelper(mesh, SELECTION_COLOR)
        outline.userData.outlineFor = id
        engine.scene.add(outline)
        engine.outlines.set(id, outline)
      }
      const primary = state.selection.map(id => engine.meshes.get(id)).find((mesh): mesh is THREE.Object3D => !!mesh && !state.objects.find(object => object.id === mesh.userData.editorObjectId)?.locked)
      if (primary) engine.gizmo.attach(primary)
    }
  }, [state.selection, state.objects, state.preview])

  useEffect(() => {
    const engine = engineRef.current
    if (!engine) return
    engine.gizmo.setMode(gizmo)
    engine.gizmo.setSpace(space)
    engine.gizmo.setTranslationSnap(state.grid)
    engine.gizmo.setRotationSnap(THREE.MathUtils.degToRad(15))
    engine.gizmo.setScaleSnap(0.1)
  }, [gizmo, space, state.grid])

  return (
    <div className={`ory-editor-viewport-wrap${className ? ` ${className}` : ''}`}>
      <div ref={mountRef} className="ory-editor-viewport" role="application" aria-label="3D scene viewport" data-testid="editor-viewport" />
      <div ref={marqueeRef} className="ory-editor-marquee" aria-hidden />
      {stats && <div className="ory-editor-perf" role="status" aria-label="Editor performance">{formatStats(stats)}</div>}
    </div>
  )
}
