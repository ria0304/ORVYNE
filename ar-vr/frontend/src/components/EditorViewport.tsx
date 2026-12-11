/**
 * Live Three.js viewport for the ORVYNE world editor.
 *
 * It renders the exact `EditorState` document the Studio edits: asset meshes,
 * grid, selection outlines and translate/rotate/scale gizmos. Picking writes
 * back through `onSelect`; a finished gizmo drag is committed once through
 * `onTransform` so the editor core owns undo/redo and the document format.
 */
import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js'
import { createAssetMesh } from '../lib/venues3d'
import { disposeObject } from '../lib/scene'
import type { EditorState, ObjectTransform } from '../lib/editor'

export type GizmoMode = 'translate' | 'rotate' | 'scale'

export interface EditorViewportProps {
  state: EditorState
  gizmo: GizmoMode
  onSelect(id: string, additive: boolean): void
  onTransform(transforms: Record<string, ObjectTransform>): void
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
}

const SELECTION_COLOR = 0xffd166

export function EditorViewport({ state, gizmo, onSelect, onTransform, className }: EditorViewportProps) {
  const mountRef = useRef<HTMLDivElement | null>(null)
  const engineRef = useRef<Engine | null>(null)
  const stateRef = useRef(state)
  const callbacksRef = useRef({ onSelect, onTransform })
  const dragStartRef = useRef<Map<string, ObjectTransform> | null>(null)
  stateRef.current = state
  callbacksRef.current = { onSelect, onTransform }

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x11121a)
    scene.fog = new THREE.Fog(0x11121a, 22, 55)

    const camera = new THREE.PerspectiveCamera(55, Math.max(1, mount.clientWidth) / Math.max(1, mount.clientHeight), 0.1, 200)
    camera.position.set(6, 5, 8)

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(Math.max(1, mount.clientWidth), Math.max(1, mount.clientHeight))
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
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

    const gizmoControl = new TransformControls(camera, renderer.domElement)
    gizmoControl.setSize(0.9)
    scene.add(gizmoControl.getHelper())

    const engine: Engine = { scene, camera, renderer, controls, gizmo: gizmoControl, grid, meshes: new Map(), outlines: new Map(), frame: 0 }
    engineRef.current = engine

    let pointerDown: { x: number; y: number } | null = null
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
      if (event.button !== 0) return
      pointerDown = { x: event.clientX, y: event.clientY }
    }
    const onPointerUp = (event: PointerEvent) => {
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
    }
    renderer.domElement.addEventListener('pointerdown', onPointerDown)
    renderer.domElement.addEventListener('pointerup', onPointerUp)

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
    gizmoControl.addEventListener('mouseUp', () => {
      const attached = gizmoControl.object
      const start = dragStartRef.current
      dragStartRef.current = null
      if (!attached || !start) return
      const id = attached.userData?.editorObjectId as string | undefined
      const before = id ? start.get(id) : undefined
      if (!id || !before) return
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
      callbacksRef.current.onTransform(transforms)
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

    const loop = () => {
      engine.frame = requestAnimationFrame(loop)
      controls.update()
      renderer.render(scene, camera)
    }
    loop()

    return () => {
      cancelAnimationFrame(engine.frame)
      observer.disconnect()
      renderer.domElement.removeEventListener('pointerdown', onPointerDown)
      renderer.domElement.removeEventListener('pointerup', onPointerUp)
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
      ground.geometry.dispose()
      ;(ground.material as THREE.Material).dispose()
      grid.geometry.dispose()
      const gridMaterials = Array.isArray(grid.material) ? grid.material : [grid.material]
      gridMaterials.forEach(entry => entry.dispose())
      renderer.dispose()
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement)
      engineRef.current = null
    }
  }, [])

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
    engineRef.current?.gizmo.setMode(gizmo)
  }, [gizmo])

  return <div ref={mountRef} className={`ory-editor-viewport${className ? ` ${className}` : ''}`} role="application" aria-label="3D scene viewport" data-testid="editor-viewport" />
}
