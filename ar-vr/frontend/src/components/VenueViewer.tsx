import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { PLAYER_RADIUS, resolveCollisions } from '../lib/collision'
import { OBJECT_INTERACTIONS, type WorldObjectKind } from '../lib/interactions'
import { countersFromInfo, formatStats, PerformanceMonitor, type FrameStats } from '../lib/performance'
import { interactWithObject } from '../lib/studio'
import { buildVenueScene, type CustomVenueObject, type VenueBuild, type VenueBlueprint, type VenueInteractiveHandle } from '../lib/venues3d'

export interface VenueViewerProps {
  blueprint: VenueBlueprint
  customObjects: CustomVenueObject[]
  canEdit: boolean
  onExit: () => void
  onEdit: () => void
}

export function VenueViewer({ blueprint, customObjects, canEdit, onExit, onEdit }: VenueViewerProps) {
  const mountRef = useRef<HTMLDivElement | null>(null)
  const buildRef = useRef<VenueBuild | null>(null)
  const keysRef = useRef<Set<string>>(new Set())
  const walkRef = useRef(false)
  const lookRef = useRef({ yaw: Math.PI, pitch: 0 })
  const playerRef = useRef(new THREE.Vector3(blueprint.spawn.x, 1.6, blueprint.spawn.z))
  const [walk, setWalk] = useState(false)
  const [stats, setStats] = useState<FrameStats | null>(null)
  const [active, setActive] = useState<VenueInteractiveHandle | null>(null)
  const [objectState, setObjectState] = useState<Record<string, unknown> | null>(null)
  const [objectError, setObjectError] = useState<string | null>(null)
  const [busyAction, setBusyAction] = useState<string | null>(null)

  useEffect(() => {
    walkRef.current = walk
  }, [walk])

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    let alive = true
    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1))
    renderer.setSize(mount.clientWidth || 640, mount.clientHeight || 480)
    renderer.shadowMap.enabled = true
    renderer.shadowMap.type = THREE.PCFSoftShadowMap
    renderer.outputColorSpace = THREE.SRGBColorSpace
    mount.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x0d1016)
    scene.fog = new THREE.Fog(0x0d1016, 28, 70)
    const camera = new THREE.PerspectiveCamera(62, (mount.clientWidth || 640) / (mount.clientHeight || 480), 0.1, 180)
    camera.position.set(blueprint.spawn.x, 2.4, blueprint.spawn.z + 5)

    const controls = new OrbitControls(camera, renderer.domElement)
    controls.target.set(0, 1.6, 0)
    controls.enableDamping = true
    controls.dampingFactor = 0.08
    controls.maxPolarAngle = Math.PI / 2 - 0.03
    controls.minDistance = 1.2
    controls.maxDistance = 40
    controls.enablePan = true

    const hemi = new THREE.HemisphereLight(0xf4ead6, 0x33302c, 1.1)
    scene.add(hemi)
    const sun = new THREE.DirectionalLight(0xfff0d8, 1.9)
    sun.position.set(9, 14, 7)
    sun.castShadow = true
    sun.shadow.mapSize.set(1024, 1024)
    sun.shadow.camera.left = -18
    sun.shadow.camera.right = 18
    sun.shadow.camera.top = 18
    sun.shadow.camera.bottom = -18
    scene.add(sun)
    const fill = new THREE.PointLight(blueprint.palette.light, 22, 24)
    fill.position.set(0, blueprint.size.height - 0.8, 0)
    scene.add(fill)

    const build = buildVenueScene(blueprint, { customObjects })
    buildRef.current = build
    scene.add(build.group)

    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    const interactiveObjects = build.interactives.map(handle => handle.object)
    let downPoint: { x: number; y: number } | null = null
    let looking = false

    const onPointerDown = (event: PointerEvent) => {
      downPoint = { x: event.clientX, y: event.clientY }
      if (walkRef.current) {
        looking = true
        renderer.domElement.setPointerCapture(event.pointerId)
      }
    }
    const onPointerMove = (event: PointerEvent) => {
      if (!looking || !walkRef.current) return
      lookRef.current.yaw -= event.movementX * 0.0028
      lookRef.current.pitch = Math.max(-1.2, Math.min(1.2, lookRef.current.pitch - event.movementY * 0.0024))
    }
    const onPointerUp = (event: PointerEvent) => {
      looking = false
      if (!downPoint || walkRef.current) return
      const moved = Math.hypot(event.clientX - downPoint.x, event.clientY - downPoint.y)
      downPoint = null
      if (moved > 6) return
      const rect = renderer.domElement.getBoundingClientRect()
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
      const hits = raycaster.intersectObjects(interactiveObjects, true)
      const hit = hits[0]
      if (!hit) {
        setActive(null)
        setObjectState(null)
        return
      }
      let node: THREE.Object3D | null = hit.object
      while (node && !node.userData.interactiveKey) node = node.parent
      if (!node) return
      const handle = build.interactives.find(entry => entry.key === node!.userData.interactiveKey)
      if (!handle) return
      setActive(handle)
      setObjectState({})
      setObjectError(null)
    }
    const onKeyDown = (event: KeyboardEvent) => {
      const tag = (event.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      keysRef.current.add(event.code)
      if (['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown'].includes(event.code) && walkRef.current) event.preventDefault()
    }
    const onKeyUp = (event: KeyboardEvent) => keysRef.current.delete(event.code)

    renderer.domElement.addEventListener('pointerdown', onPointerDown)
    renderer.domElement.addEventListener('pointermove', onPointerMove)
    renderer.domElement.addEventListener('pointerup', onPointerUp)
    renderer.domElement.addEventListener('pointercancel', onPointerUp)
    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)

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

      if (walkRef.current) {
        controls.enabled = false
        const speed = (keysRef.current.has('ShiftLeft') ? 5.2 : 2.8) * delta
        const forward = new THREE.Vector3(Math.sin(lookRef.current.yaw), 0, Math.cos(lookRef.current.yaw))
        const right = new THREE.Vector3(forward.z, 0, -forward.x)
        if (keysRef.current.has('KeyW') || keysRef.current.has('ArrowUp')) playerRef.current.addScaledVector(forward, -speed)
        if (keysRef.current.has('KeyS') || keysRef.current.has('ArrowDown')) playerRef.current.addScaledVector(forward, speed)
        if (keysRef.current.has('KeyD')) playerRef.current.addScaledVector(right, speed)
        if (keysRef.current.has('KeyA')) playerRef.current.addScaledVector(right, -speed)
        const halfW = blueprint.size.width / 2 - 0.5
        const halfD = blueprint.size.depth / 2 - 0.5
        playerRef.current.x = Math.max(-halfW, Math.min(halfW, playerRef.current.x))
        playerRef.current.z = Math.max(-halfD, Math.min(halfD + 2, playerRef.current.z))
        resolveCollisions(playerRef.current, build.colliders, PLAYER_RADIUS)
        camera.position.set(playerRef.current.x, 1.6, playerRef.current.z)
        camera.rotation.set(lookRef.current.pitch, lookRef.current.yaw, 0, 'YXZ')
      } else {
        controls.enabled = true
        controls.update()
      }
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

    return () => {
      alive = false
      observer.disconnect()
      renderer.setAnimationLoop(null)
      renderer.domElement.removeEventListener('pointerdown', onPointerDown)
      renderer.domElement.removeEventListener('pointermove', onPointerMove)
      renderer.domElement.removeEventListener('pointerup', onPointerUp)
      renderer.domElement.removeEventListener('pointercancel', onPointerUp)
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('keyup', onKeyUp)
      controls.dispose()
      build.dispose()
      renderer.dispose()
      buildRef.current = null
      if (renderer.domElement.parentElement === mount) mount.removeChild(renderer.domElement)
    }
  }, [blueprint, customObjects])

  useEffect(() => {
    if (!walk) {
      playerRef.current.set(blueprint.spawn.x, 1.6, blueprint.spawn.z)
      lookRef.current = { yaw: Math.PI, pitch: 0 }
    }
  }, [walk, blueprint.spawn])

  const touchKey = (code: string, pressed: boolean) => {
    if (pressed) keysRef.current.add(code)
    else keysRef.current.delete(code)
  }

  const act = async (action: string) => {
    if (!active) return
    setBusyAction(action)
    setObjectError(null)
    try {
      const result = await interactWithObject(active.key, active.kind, action, blueprint.destinationId, { item: 'orvyne-token' })
      setObjectState(result.state as Record<string, unknown>)
      active.applyState(result.state as Record<string, unknown>)
    } catch (error) {
      setObjectError(error instanceof Error ? error.message : 'Interaction failed')
    } finally {
      setBusyAction(null)
    }
  }

  const availableActions = active ? OBJECT_INTERACTIONS[active.kind as WorldObjectKind]?.actions ?? [active.action] : []

  return (
    <div className="ory-venue" data-testid="venue-viewer">
      <div className="ory-venue-stage" ref={mountRef} />
      <div className="ory-venue-topbar">
        <div>
          <p className="ory-eyebrow">{blueprint.style} venue</p>
          <strong>{blueprint.name}</strong>
        </div>
        <div className="ory-studio-row">
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setWalk(value => !value)} aria-pressed={walk}>
            {walk ? 'Exit walk mode' : 'Walk inside'}
          </button>
          {canEdit && <button type="button" className="ory-btn" onClick={onEdit}>Edit venue</button>}
          <button type="button" className="ory-btn ory-btn--ghost" onClick={onExit}>Leave venue</button>
        </div>
      </div>
      <div className="ory-venue-hint">
        {walk ? 'WASD to walk · drag to look · Shift to run' : 'Drag to orbit · scroll to zoom · click objects to interact'}
        {stats && <span className="ory-venue-stats" role="status" aria-label="Venue performance">{formatStats(stats)}</span>}
      </div>
      {walk && (
        <div className="ory-touch-pad" aria-label="Touch movement controls">
          {[['KeyW', '▲'], ['KeyA', '◀'], ['KeyS', '▼'], ['KeyD', '▶']].map(([code, label]) => (
            <button
              key={code}
              type="button"
              aria-label={`Move ${code}`}
              onPointerDown={() => touchKey(code, true)}
              onPointerUp={() => touchKey(code, false)}
              onPointerLeave={() => touchKey(code, false)}
            >{label}</button>
          ))}
        </div>
      )}
      {active && (
        <aside className="ory-venue-interaction" role="dialog" aria-label={`${active.label} interaction`}>
          <div className="ory-studio-row" style={{ justifyContent: 'space-between' }}>
            <strong>{active.label}</strong>
            <button type="button" aria-label="Close interaction" onClick={() => { setActive(null); setObjectState(null) }}>✕</button>
          </div>
          <p className="ory-studio-muted">{active.kind} · {active.key}</p>
          <div className="ory-studio-row">
            {availableActions.map(action => (
              <button key={action} type="button" className="ory-btn ory-btn--ghost" disabled={busyAction !== null} onClick={() => void act(action)}>
                {action.replaceAll('_', ' ')}
              </button>
            ))}
          </div>
          {objectState && <pre className="ory-studio-ai">{JSON.stringify(objectState, null, 2)}</pre>}
          {objectError && <p className="ory-studio-error" role="alert">{objectError}</p>}
        </aside>
      )}
    </div>
  )
}
