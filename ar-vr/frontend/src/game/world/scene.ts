import * as THREE from 'three'
import { Reflector } from 'three/addons/objects/Reflector.js'
import type { WallCollider } from '../../lib/collision'
import { expressionForHour } from '../../lib/environment'
import { buildNeighbourhood } from './neighbourhood'

export interface WorldLayout {
  colliders: WallCollider[]
  mirror: THREE.Vector3
  studio: THREE.Vector3
  spawn: THREE.Vector3
  /** Shared window material; WorldCanvas raises its glow at night. */
  litWindowMaterial: THREE.MeshStandardMaterial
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

function textTexture(text: string, sub = ''): THREE.CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = 1024
  canvas.height = 256
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#14111a'
  ctx.fillRect(0, 0, 1024, 256)
  const grad = ctx.createLinearGradient(0, 0, 1024, 0)
  grad.addColorStop(0, '#c9a24a')
  grad.addColorStop(0.5, '#f4dfb8')
  grad.addColorStop(1, '#c9a24a')
  ctx.strokeStyle = grad
  ctx.lineWidth = 6
  ctx.strokeRect(14, 14, 996, 228)
  ctx.fillStyle = '#f4dfb8'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = '600 108px Georgia, serif'
  ctx.fillText(text, 512, sub ? 112 : 128)
  if (sub) {
    ctx.fillStyle = 'rgba(216,185,138,0.72)'
    ctx.font = '500 30px Inter, sans-serif'
    ctx.letterSpacing = '10px'
    ctx.fillText(sub, 512, 206)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 4
  return texture
}

function buildSky(scene: THREE.Scene) {
  const material = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {},
    vertexShader: `
      varying vec3 vWorld;
      void main() {
        vec4 world = modelMatrix * vec4(position, 1.0);
        vWorld = world.xyz;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      varying vec3 vWorld;
      void main() {
        float h = clamp(normalize(vWorld).y * 0.5 + 0.5, 0.0, 1.0);
        vec3 low = vec3(0.055, 0.045, 0.075);
        vec3 high = vec3(0.018, 0.028, 0.055);
        vec3 col = mix(low, high, pow(h, 0.75));
        float glow = pow(max(0.0, 1.0 - h), 3.0);
        col += vec3(0.32, 0.17, 0.07) * glow;
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  })
  const sky = new THREE.Mesh(new THREE.SphereGeometry(80, 32, 20), material)
  scene.add(sky)
  const positions: number[] = []
  for (let i = 0; i < 420; i += 1) {
    const theta = Math.random() * Math.PI * 2
    const phi = Math.acos(0.25 + Math.random() * 0.75)
    const r = 62
    positions.push(
      Math.sin(phi) * Math.cos(theta) * r,
      Math.cos(phi) * r,
      Math.sin(phi) * Math.sin(theta) * r,
    )
  }
  const starGeo = new THREE.BufferGeometry()
  starGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
    color: 0xdfe6ff, size: 0.18, sizeAttenuation: true, transparent: true, opacity: 0.65,
  }))
  scene.add(stars)
}

export function buildWorld(scene: THREE.Scene): WorldLayout {
  scene.background = new THREE.Color(0x090b12)
  scene.fog = new THREE.Fog(0x0b0d16, 20, 54)
  buildSky(scene)

  // Sun/moon/ambient now come from lib/environment.createEnvironment()
  // (owned by WorldCanvas) so the Lane gets a real day/night cycle.
  const mirrorLight = new THREE.PointLight(0xffc98a, 10, 9, 2)
  mirrorLight.position.set(-3.6, 2.2, 8)
  scene.add(mirrorLight)

  const street = new THREE.Mesh(new THREE.PlaneGeometry(70, 55), mat(0x141821, 1))
  street.rotation.x = -Math.PI / 2
  // Just above the environment ground plane (-0.02) to avoid z-fighting.
  street.position.set(0, -0.005, -8)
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
  let lampIndex = 0
  for (const x of [-5.2, 5.2]) {
    for (let z = 1; z > -34; z -= 8) {
      scene.add(box(0.12, 0.06, 0.12, 0x9d8254, x, 0.04, z))
      const lamp = box(0.15, 5.2, 0.15, 0x2b2e37, x, 2.6, z, 0.6, 0.4)
      scene.add(lamp)
      // Every second lamp glows without a real PointLight: fifteen point
      // lights were the Lane's main frame cost, and emissive heads read
      // the same from the street. Real lights stay on alternate lamps.
      if (lampIndex % 2 === 0) {
        const glow = new THREE.PointLight(0xffc078, 4, 9, 2)
        glow.position.set(x, 5.2, z)
        scene.add(glow)
      }
      scene.add(box(0.75, 0.18, 0.75, 0xffd79b, x, 5.1, z, 0.5))
      lampIndex++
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
  const glass = new Reflector(new THREE.PlaneGeometry(1.55, 2.45), {
    color: 0x8f9aa6,
    clipBias: 0.003,
    textureWidth: 512,
    textureHeight: 512,
  })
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
  const sign = new THREE.Mesh(
    new THREE.BoxGeometry(4.4, 0.8, 0.2),
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: textTexture('STUDIO 12', 'ORVYNE LANE'),
      emissive: 0xd8b98a,
      emissiveIntensity: 0.22,
      roughness: 0.45,
      metalness: 0.35,
    }),
  )
  sign.position.set(0, 4.5, -26.58)
  scene.add(sign)
  const doorGlow = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 2.6), new THREE.MeshBasicMaterial({
    color: 0xffd7a0, transparent: true, opacity: 0.18,
  }))
  doorGlow.position.set(0, 1.4, -26.44)
  scene.add(doorGlow)
  scene.add(new THREE.PointLight(0xffbe78, 9, 10, 2).translateX(0).translateY(2.2).translateZ(-25.4))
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

  // The neighbourhood flanks the Lane between home and Studio 12.
  const { litWindowMaterial } = buildNeighbourhood(scene, colliders)

  return { colliders, mirror, studio, spawn: new THREE.Vector3(0, 0, 9), litWindowMaterial }
}

export interface LunaPresence {
  group: THREE.Group
  /**
   * Follow the player at a yaw-relative shoulder offset. `hour` is the
   * world hour (0..24); Luna dims toward sleepy after dark using the
   * tested lib/environment.expressionForHour mapping.
   */
  animate: (dt: number, target: THREE.Vector3, elapsed: number, yaw?: number, hour?: number) => void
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

  const offset = new THREE.Vector3(1.05, 1.35, 0.9)
  const desired = new THREE.Vector3()
  const eyeMat = eye.material as THREE.MeshStandardMaterial
  return {
    group,
    animate(dt, target, elapsed, yaw = 0, hour = 12) {
      // Shoulder offset rotates with the player, so Luna stays at their
      // right-rear instead of drifting to a fixed compass corner.
      desired.copy(offset)
      desired.y = 1.35 + Math.sin(elapsed * 2.2) * 0.08
      desired.applyAxisAngle(new THREE.Vector3(0, 1, 0), yaw)
      desired.add(target)
      group.position.lerp(desired, Math.min(1, dt * 3.2))
      // Luna's eye sits at local -Z; face along the player's forward (-Z rotated by yaw).
      group.rotation.y = yaw
      ring.rotation.z += dt * 0.9
      const expression = expressionForHour(hour)
      const targetIntensity = expression === 'sleepy' ? 0.7 : expression === 'happy' ? 3 : 2.2
      eyeMat.emissiveIntensity += (targetIntensity - eyeMat.emissiveIntensity) * Math.min(1, dt * 2)
    },
  }
}


export interface InesPresence {
  group: THREE.Group
  animate: (dt: number, elapsed: number) => void
}

export function buildInes(): InesPresence {
  const group = new THREE.Group()
  group.name = 'ines'
  const skin = mat(0xc98d64, 0.72)
  const dress = mat(0x8d3f3a, 0.88)
  const hair = mat(0x2a1d1a, 0.92)

  const skirt = new THREE.Mesh(new THREE.ConeGeometry(0.46, 1.05, 22), dress)
  skirt.position.y = 0.53
  skirt.castShadow = true
  group.add(skirt)
  const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.22, 0.44, 8, 16), dress)
  torso.position.y = 1.24
  torso.castShadow = true
  group.add(torso)
  for (const side of [-1, 1]) {
    const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.5, 6, 12), skin)
    arm.position.set(side * 0.31, 1.18, 0)
    arm.rotation.z = side * 0.24
    arm.castShadow = true
    group.add(arm)
  }
  const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.08, 0.12, 12), skin)
  neck.position.y = 1.55
  group.add(neck)
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.2, 20, 16), skin)
  head.position.y = 1.72
  head.castShadow = true
  group.add(head)
  const bun = new THREE.Mesh(new THREE.SphereGeometry(0.13, 16, 12), hair)
  bun.position.set(0.05, 1.86, 0.04)
  group.add(bun)
  const fringe = new THREE.Mesh(new THREE.SphereGeometry(0.205, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.55), hair)
  fringe.position.y = 1.77
  fringe.rotation.x = 0.18
  group.add(fringe)
  const eyes = new THREE.Mesh(new THREE.SphereGeometry(0.018, 8, 6), new THREE.MeshBasicMaterial({ color: 0x231a16 }))
  for (const side of [-1, 1]) {
    const eye = eyes.clone()
    eye.position.set(side * 0.075, 1.73, -0.185)
    group.add(eye)
  }
  group.position.set(1.55, 0, -21.4)
  group.rotation.y = -0.35

  return {
    group,
    animate(dt, elapsed) {
      group.position.y = Math.sin(elapsed * 1.4) * 0.008
      group.rotation.y = -0.35 + Math.sin(elapsed * 0.5) * 0.06
    },
  }
}
