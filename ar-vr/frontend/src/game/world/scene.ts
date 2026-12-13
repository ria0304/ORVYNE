import * as THREE from 'three'
import type { WallCollider } from '../../lib/collision'

export interface WorldLayout {
  colliders: WallCollider[]
  mirror: THREE.Vector3
  studio: THREE.Vector3
  spawn: THREE.Vector3
}

const mat = (color: number, roughness = 0.85, metalness = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness, metalness })

function box(
  width: number, height: number, depth: number,
  color: number, x: number, y: number, z: number,
  roughness = 0.85, metalness = 0,
) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), mat(color, roughness, metalness))
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function collider(ax: number, az: number, bx: number, bz: number, r = 0.16): WallCollider {
  return { ax, az, bx, bz, r }
}

export function buildWorld(scene: THREE.Scene): WorldLayout {
  scene.background = new THREE.Color(0x090b12)
  scene.fog = new THREE.Fog(0x090b12, 24, 58)

  const hemi = new THREE.HemisphereLight(0xffe6c4, 0x1a2030, 1.15)
  scene.add(hemi)
  const sun = new THREE.DirectionalLight(0xffd9a8, 1.5)
  sun.position.set(9, 16, 11)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.camera.left = -22
  sun.shadow.camera.right = 22
  sun.shadow.camera.top = 22
  sun.shadow.camera.bottom = -22
  scene.add(sun)
  const mirrorLight = new THREE.PointLight(0xffc98a, 10, 9, 2)
  mirrorLight.position.set(-3.6, 2.2, 8)
  scene.add(mirrorLight)

  const street = new THREE.Mesh(new THREE.PlaneGeometry(70, 55), mat(0x141821, 1))
  street.rotation.x = -Math.PI / 2
  street.position.set(0, -0.02, -8)
  street.receiveShadow = true
  scene.add(street)

  const road = new THREE.Mesh(new THREE.PlaneGeometry(8, 44), mat(0x232733, 0.95))
  road.rotation.x = -Math.PI / 2
  road.position.set(0, 0.01, -13)
  road.receiveShadow = true
  scene.add(road)
  for (let z = 4; z > -34; z -= 4) {
    scene.add(box(0.18, 0.02, 1.4, 0xcbb27d, 0, 0.03, z, 0.8))
  }
  for (const x of [-5.2, 5.2]) {
    for (let z = 1; z > -34; z -= 8) {
      scene.add(box(0.12, 0.06, 0.12, 0x9d8254, x, 0.04, z))
      const lamp = box(0.15, 5.2, 0.15, 0x2b2e37, x, 2.6, z, 0.6, 0.4)
      scene.add(lamp)
      const glow = new THREE.PointLight(0xffc078, 4, 9, 2)
      glow.position.set(x, 5.2, z)
      scene.add(glow)
      scene.add(box(0.75, 0.18, 0.75, 0xffd79b, x, 5.1, z, 0.5))
    }
  }

  // Home shell: x -5..5, z 2..14, with a 3 m front doorway.
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(10, 12), mat(0x3a2d25, 0.92))
  floor.rotation.x = -Math.PI / 2
  floor.position.set(0, 0, 8)
  floor.receiveShadow = true
  scene.add(floor)
  scene.add(box(9.2, 0.04, 10.8, 0x5a4133, 0, 0.03, 8, 1))
  scene.add(box(9.4, 0.1, 0.16, 0xd8b98a, 0, 0.06, 2.1, 0.7, 0.2))
  scene.add(box(0.16, 0.1, 11.8, 0xd8b98a, -4.95, 0.06, 8, 0.7, 0.2))
  scene.add(box(0.16, 0.1, 11.8, 0xd8b98a, 4.95, 0.06, 8, 0.7, 0.2))

  const wallColor = 0x24222c
  scene.add(box(10, 4.5, 0.22, wallColor, 0, 2.25, 14))
  scene.add(box(0.22, 4.5, 12, wallColor, -5, 2.25, 8))
  scene.add(box(0.22, 4.5, 12, wallColor, 5, 2.25, 8))
  scene.add(box(3.5, 4.5, 0.22, wallColor, -3.25, 2.25, 2))
  scene.add(box(3.5, 4.5, 0.22, wallColor, 3.25, 2.25, 2))

  const colliders: WallCollider[] = [
    collider(-5, 14, 5, 14), collider(-5, 2, -5, 14), collider(5, 2, 5, 14),
    collider(-5, 2, -1.5, 2), collider(1.5, 2, 5, 2),
  ]

  // Mirror on the west wall.
  const mirror = new THREE.Vector3(-3.9, 0, 8)
  const frame = box(0.18, 2.8, 1.8, 0xd8b98a, -4.82, 1.65, 8, 0.35, 0.55)
  scene.add(frame)
  const glass = new THREE.Mesh(new THREE.PlaneGeometry(1.55, 2.45), new THREE.MeshStandardMaterial({
    color: 0xa9c0cf, roughness: 0.08, metalness: 0.82,
  }))
  glass.rotation.y = Math.PI / 2
  glass.position.set(-4.71, 1.65, 8)
  scene.add(glass)
  scene.add(new THREE.PointLight(0xffe0b0, 5, 6, 2).translateX(-4.2).translateY(3).translateZ(8))

  // A compact lived-in room: rug, sofa, low table, plant, lamp.
  const rug = new THREE.Mesh(new THREE.PlaneGeometry(5.2, 3.8), mat(0x6e3c34, 1))
  rug.rotation.x = -Math.PI / 2
  rug.position.set(1.1, 0.05, 9.2)
  scene.add(rug)
  scene.add(box(3.2, 0.55, 1.2, 0xa67a5a, 1.2, 0.45, 11.8))
  scene.add(box(3.2, 0.7, 0.28, 0x8f6448, 1.2, 0.9, 12.25))
  scene.add(box(1.7, 0.34, 0.85, 0xc59b72, 1.05, 0.4, 8.9, 0.65))
  scene.add(box(0.5, 0.9, 0.5, 0x3f6b56, -2.6, 0.45, 12.7))
  const plant = new THREE.Mesh(new THREE.SphereGeometry(0.75, 16, 12), mat(0x4f8a68, 0.9))
  plant.position.set(-2.6, 1.5, 12.7)
  plant.castShadow = true
  scene.add(plant)
  scene.add(box(0.6, 3.4, 0.6, 0x2b2a31, 3.8, 1.7, 12.7, 0.6, 0.3))
  const shade = new THREE.Mesh(new THREE.ConeGeometry(0.75, 0.8, 24, 1, true), mat(0xffd79b, 0.7))
  shade.position.set(3.8, 3.6, 12.7)
  scene.add(shade)
  scene.add(new THREE.PointLight(0xffc078, 7, 9, 2).translateX(3.8).translateY(3.2).translateZ(12.7))

  // Studio 12 facade at the end of the Lane.
  const studio = new THREE.Vector3(0, 0, -22)
  scene.add(box(13, 6, 0.4, 0x1d1b24, 0, 3, -27))
  scene.add(box(0.4, 6, 5, 0x1d1b24, -6.5, 3, -24.5))
  scene.add(box(0.4, 6, 5, 0x1d1b24, 6.5, 3, -24.5))
  scene.add(box(3.2, 3.3, 0.22, 0xc69a5d, 0, 1.65, -26.7, 0.45, 0.35))
  scene.add(box(2.6, 2.8, 0.12, 0x1a171d, 0, 1.4, -26.55, 0.4))
  const sign = new THREE.Mesh(new THREE.BoxGeometry(4.4, 0.8, 0.2), mat(0xd8b98a, 0.4, 0.45))
  sign.position.set(0, 4.5, -26.7)
  scene.add(sign)
  const awning = box(4.6, 0.15, 1.4, 0x8d3f3a, 0, 3.35, -25.9, 0.8)
  scene.add(awning)
  const marker = new THREE.Mesh(new THREE.RingGeometry(1.1, 1.35, 40), new THREE.MeshBasicMaterial({
    color: 0xf0d9b5, transparent: true, opacity: 0.7, side: THREE.DoubleSide,
  }))
  marker.rotation.x = -Math.PI / 2
  marker.position.set(0, 0.06, -22)
  scene.add(marker)
  const markerLight = new THREE.PointLight(0xf0d9b5, 4, 6, 2)
  markerLight.position.set(0, 1.2, -22)
  scene.add(markerLight)

  // Warm windows and a few street trees make the Lane feel occupied.
  for (const [x, z, color] of [[-6.2, -6, 0xffc078], [6.2, -12, 0xf0a860], [-6.2, -19, 0xffd6a0]] as const) {
    scene.add(box(2.6, 1.5, 0.15, color, x, 2.2, z, 0.7))
    scene.add(box(3.2, 0.18, 0.5, 0x3d3034, x, 3.1, z, 0.8))
  }
  for (const [x, z] of [[-7.3, -3], [7.3, -17]] as const) {
    scene.add(box(0.35, 2.6, 0.35, 0x4a3428, x, 1.3, z))
    const crown = new THREE.Mesh(new THREE.SphereGeometry(1.15, 16, 12), mat(0x3e6b55, 0.95))
    crown.position.set(x, 3.1, z)
    crown.castShadow = true
    scene.add(crown)
  }

  return { colliders, mirror, studio, spawn: new THREE.Vector3(0, 0, 9) }
}

export interface LunaPresence {
  group: THREE.Group
  animate: (dt: number, target: THREE.Vector3, elapsed: number) => void
}

export function buildLuna(): LunaPresence {
  const group = new THREE.Group()
  group.name = 'luna'
  const body = new THREE.Mesh(new THREE.SphereGeometry(0.32, 24, 18), new THREE.MeshStandardMaterial({
    color: 0xf4e8e0, roughness: 0.35, metalness: 0.2, emissive: 0x5f3344, emissiveIntensity: 0.35,
  }))
  body.castShadow = true
  group.add(body)
  const eye = new THREE.Mesh(new THREE.SphereGeometry(0.11, 20, 14), new THREE.MeshStandardMaterial({
    color: 0xffc2d4, emissive: 0xff7fa6, emissiveIntensity: 2.4, roughness: 0.2,
  }))
  eye.position.set(0.2, 0.05, -0.26)
  group.add(eye)
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.46, 0.018, 8, 48), new THREE.MeshStandardMaterial({
    color: 0xe08aa8, emissive: 0xe08aa8, emissiveIntensity: 1.1, metalness: 0.5, roughness: 0.3,
  }))
  ring.rotation.x = Math.PI / 2.6
  group.add(ring)
  const light = new THREE.PointLight(0xe08aa8, 2.2, 4, 2)
  group.add(light)

  return {
    group,
    animate(dt, target, elapsed) {
      const desired = target.clone().add(new THREE.Vector3(1.05, 1.35 + Math.sin(elapsed * 2.2) * 0.08, 0.9))
      group.position.lerp(desired, Math.min(1, dt * 3.2))
      group.rotation.y += dt * 0.5
      ring.rotation.z += dt * 0.9
    },
  }
}
