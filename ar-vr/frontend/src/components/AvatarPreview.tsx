import { useEffect, useRef } from 'react'
import * as THREE from 'three'
import { createAvatar, type AvatarOutfitPiece } from '../lib/avatar'
import type { AvatarProps } from './AvatarCustomisation'
import { avatarBodyKey } from '../lib/avatarIdentity'

/** A small live Three.js preview of the actual in-world avatar mesh. */
export function AvatarPreview({
  avatarProps,
  avatarOutfit,
  height = 320,
  expression = 'neutral',
}: {
  avatarProps: AvatarProps
  avatarOutfit?: AvatarOutfitPiece[]
  height?: number
  expression?: 'neutral' | 'happy'
}) {
  const hostRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x0b1220)
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 50)
    camera.position.set(0, 1.35, 3.6)
    camera.lookAt(0, 1.0, 0)
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.shadowMap.enabled = true
    host.appendChild(renderer.domElement)
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.display = 'block'
    renderer.domElement.setAttribute('data-testid', 'avatar-3d-canvas')

    const ambient = new THREE.AmbientLight(0xffffff, 1.1)
    const key = new THREE.DirectionalLight(0xffffff, 2.2)
    key.position.set(2.5, 4, 3)
    key.castShadow = true
    const rim = new THREE.DirectionalLight(0x8b9cff, 1.1)
    rim.position.set(-3, 2, -2)
    scene.add(ambient, key, rim)

    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(1.6, 40),
      new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.9 }),
    )
    floor.rotation.x = -Math.PI / 2
    floor.receiveShadow = true
    scene.add(floor)

    const avatar = createAvatar(avatarProps, avatarOutfit ?? [])
    scene.add(avatar.mesh)
    avatar.mesh.rotation.y = Math.PI

    let frame = 0
    let raf = 0
    const clock = new THREE.Clock()
    const resize = () => {
      const w = host.clientWidth || 320
      const h = height
      renderer.setSize(w, h, false)
      camera.aspect = w / h
      camera.updateProjectionMatrix()
    }
    resize()
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null
    observer?.observe(host)

    const tick = () => {
      const dt = Math.min(0.05, clock.getDelta())
      frame += 1
      avatar.animate(dt, { moving: Math.floor(frame / 150) % 2 === 1, speed: 0.7, onGround: true, expression })
      if (frame % 30 === 1) {
        // Surfaced for the browser: which body is drawn and whether its skeleton verified.
        const rig = avatar.rigStatus()
        host.setAttribute('data-rig-ok', String(rig.ok))
        host.setAttribute('data-rig-source', rig.source)
        if (rig.reason) host.setAttribute('data-rig-reason', rig.reason); else host.removeAttribute('data-rig-reason')
      }
      renderer.render(scene, camera)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)

    return () => {
      cancelAnimationFrame(raf)
      observer?.disconnect()
      avatar.dispose()
      floor.geometry.dispose()
      ;(floor.material as THREE.Material).dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      renderer.domElement.remove()
    }
    // The avatar is rebuilt when the identity or outfit changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [avatarProps.type, avatarProps.primary, avatarProps.secondary, avatarBodyKey(avatarProps), avatarOutfit?.map(p => `${p.kind}:${p.color}`).join('|'), expression])

  return (
    <div
      ref={hostRef}
      role="img"
      aria-label="Live 3D avatar preview"
      data-avatar-body={avatarBodyKey(avatarProps)}
      style={{ height, width: '100%', borderRadius: 12, overflow: 'hidden', border: '1px solid var(--ory-line-strong)' }}
    />
  )
}
