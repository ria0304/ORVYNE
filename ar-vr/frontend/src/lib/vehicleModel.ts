import * as THREE from 'three'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

/**
 * A recognisable modern coupe built from a bevelled side-profile extrusion, glass greenhouse, spoked wheels and lit
 * lamps. Forward is -Z, matching stepVehicle. Units are metres; footprint is ~1.95 x 4.5.
 */

export interface CarModel {
  group: THREE.Group
  wheels: THREE.Object3D[]
  frontWheelPivots: THREE.Group[]
  /** Brake-light material; emissive is raised while braking. */
  brakeLights: THREE.MeshStandardMaterial
  headlightMaterial: THREE.MeshStandardMaterial
  /** Spot lights for night driving. */
  beams: THREE.SpotLight[]
  update(state: { speed: number; steer: number; braking: boolean; night: number; dt: number }): void
  dispose(): void
}

export interface SuvModel {
  group: THREE.Group
  wheels: THREE.Object3D[]
  frontWheelPivots: THREE.Group[]
  brakeLights: THREE.MeshStandardMaterial
  headlightMaterial: THREE.MeshStandardMaterial
  beams: THREE.SpotLight[]
  update(state: { speed: number; steer: number; braking: boolean; night: number; dt: number }): void
  dispose(): void
}

export interface MotorcycleModel {
  group: THREE.Group
  wheels: THREE.Object3D[]
  brakeLights: THREE.MeshStandardMaterial
  headlightMaterial: THREE.MeshStandardMaterial
  beams: THREE.SpotLight[]
  update(state: { speed: number; steer: number; braking: boolean; night: number; dt: number }): void
  dispose(): void
}

const L = 4.5
const H_BODY = 0.62
const W = 1.95

function bodyShape(): THREE.Shape {
  // Side profile in (z, y) space, nose on the left (-z). Rounded hood, raked windscreen is handled by the cabin.
  const s = new THREE.Shape()
  const hl = L / 2
  s.moveTo(-hl, 0.38)
  s.bezierCurveTo(-hl, 0.62, -hl + 0.25, 0.78, -hl + 0.8, 0.84) // nose to hood
  s.lineTo(-0.3, 0.9)
  s.lineTo(0.9, 0.92) // roof-line base (cabin sits above)
  s.bezierCurveTo(1.7, 0.92, hl - 0.15, 0.9, hl, 0.78) // boot
  s.lineTo(hl, 0.36)
  s.lineTo(hl - 0.2, 0.28)
  s.lineTo(-hl + 0.2, 0.28)
  s.closePath()
  return s
}

export function createCarModel(paintColor = 0x1d4ed8): CarModel {
  const group = new THREE.Group()
  group.name = 'player-car'

  const paint = new THREE.MeshPhysicalMaterial({
    color: paintColor, metalness: 0.7, roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.04, envMapIntensity: 1.3,
  })
  const glass = new THREE.MeshPhysicalMaterial({
    color: 0x0a121c, metalness: 0.2, roughness: 0.04, transmission: 0, transparent: true, opacity: 0.82, envMapIntensity: 1.6,
  })
  const rubber = new THREE.MeshStandardMaterial({ color: 0x0c0d10, roughness: 0.92 })
  const rim = new THREE.MeshStandardMaterial({ color: 0xc9ced6, metalness: 1, roughness: 0.22 })
  const trim = new THREE.MeshStandardMaterial({ color: 0x14161b, roughness: 0.55, metalness: 0.3 })
  const chrome = new THREE.MeshStandardMaterial({ color: 0xe5e7eb, metalness: 1, roughness: 0.12 })
  const brakeLights = new THREE.MeshStandardMaterial({ color: 0x6b0a0a, emissive: 0xff1a1a, emissiveIntensity: 0.25, roughness: 0.3 })
  const headlightMaterial = new THREE.MeshStandardMaterial({ color: 0xf4f6ff, emissive: 0xfff4d6, emissiveIntensity: 0.2, roughness: 0.1 })

  // Body: extrude the profile across the car's width, bevelled for soft panel edges.
  const body = new THREE.Mesh(
    new THREE.ExtrudeGeometry(bodyShape(), { depth: W - 0.3, bevelEnabled: true, bevelThickness: 0.14, bevelSize: 0.12, bevelSegments: 5, curveSegments: 18 }),
    paint,
  )
  body.rotation.y = -Math.PI / 2 // profile x -> world -z (forward), depth -> world x
  body.position.set(-(W - 0.3) / 2, 0.12, 0)
  body.castShadow = true
  body.receiveShadow = true
  group.add(body)

  // Greenhouse (cabin glass) — tapered box with raked pillars via vertex pinching.
  const cabinGeo = new THREE.BoxGeometry(W - 0.42, 0.56, 2.15, 1, 1, 1)
  const pos = cabinGeo.attributes.position
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i)
    const z = pos.getZ(i)
    if (y > 0) {
      pos.setX(i, pos.getX(i) * 0.84)
      pos.setZ(i, z * (z < 0 ? 0.74 : 0.62)) // steeper screen, fastback rear
    }
  }
  cabinGeo.computeVertexNormals()
  const cabin = new THREE.Mesh(cabinGeo, glass)
  cabin.position.set(0, 1.28, 0.18)
  cabin.castShadow = true
  group.add(cabin)
  const roof = new THREE.Mesh(new THREE.BoxGeometry(W - 0.74, 0.04, 1.35), paint)
  roof.position.set(0, 1.575, 0.28)
  roof.castShadow = true
  group.add(roof)

  // Lower trim: splitter, diffuser, side skirts.
  const splitter = new THREE.Mesh(new THREE.BoxGeometry(W - 0.1, 0.07, 0.34), trim)
  splitter.position.set(0, 0.22, -L / 2 + 0.08)
  const diffuser = new THREE.Mesh(new THREE.BoxGeometry(W - 0.2, 0.12, 0.3), trim)
  diffuser.position.set(0, 0.26, L / 2 - 0.06)
  const skirtL = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.1, 2.5), trim)
  skirtL.position.set(-W / 2 + 0.06, 0.26, 0.1)
  const skirtR = skirtL.clone(); skirtR.position.x *= -1
  const grille = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.22, 0.05), trim)
  grille.position.set(0, 0.5, -L / 2 - 0.02)
  group.add(splitter, diffuser, skirtL, skirtR, grille)

  // Lamps
  const headGeo = new THREE.BoxGeometry(0.52, 0.12, 0.08)
  const tailGeo = new THREE.BoxGeometry(0.66, 0.1, 0.07)
  const lampParts: THREE.Mesh[] = []
  for (const sx of [-1, 1]) {
    const head = new THREE.Mesh(headGeo, headlightMaterial)
    head.position.set(sx * 0.68, 0.66, -L / 2 + 0.04)
    head.rotation.y = sx * 0.12
    const tail = new THREE.Mesh(tailGeo, brakeLights)
    tail.position.set(sx * 0.62, 0.74, L / 2 + 0.01)
    const mirror = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 0.16), paint)
    mirror.position.set(sx * (W / 2 - 0.02), 1.12, -0.55)
    const exhaust = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.12, 12), chrome)
    exhaust.rotation.x = Math.PI / 2
    exhaust.position.set(sx * 0.42, 0.3, L / 2 + 0.05)
    group.add(head, tail, mirror, exhaust)
    lampParts.push(head, tail, mirror, exhaust)
  }
  const plate = new THREE.Mesh(new THREE.BoxGeometry(0.52, 0.12, 0.02), new THREE.MeshStandardMaterial({ color: 0xf3f4f6, roughness: 0.5 }))
  plate.position.set(0, 0.55, L / 2 + 0.04)
  group.add(plate)

  // R2 A2: merge static body parts by material (16 meshes → 8). Wheels,
  // lights beams and the animated materials are untouched: merged meshes
  // keep the same material instances the update loop drives.
  {
    const statics = [body, roof, splitter, diffuser, skirtL, skirtR, grille, plate, ...lampParts]
    const byMat = new Map<THREE.Material, THREE.Mesh[]>()
    for (const part of statics) {
      const list = byMat.get(part.material as THREE.Material) ?? []
      list.push(part)
      byMat.set(part.material as THREE.Material, list)
    }
    for (const [material, parts] of byMat) {
      if (parts.length < 2) continue
      const geos = parts.map(part => {
        part.updateMatrix()
        let geo: THREE.BufferGeometry = part.geometry.clone()
        if (geo.index) geo = geo.toNonIndexed()
        geo.applyMatrix4(part.matrix)
        return geo
      })
      const mergedGeo = mergeGeometries(geos, false)
      geos.forEach(geo => geo.dispose())
      if (!mergedGeo) continue
      const merged = new THREE.Mesh(mergedGeo, material)
      merged.castShadow = parts.some(part => part.castShadow)
      merged.receiveShadow = parts.some(part => part.receiveShadow)
      for (const part of parts) group.remove(part)
      group.add(merged)
    }
  }

  // Wheels: tyre + rim + five spokes; fronts sit in steering pivots.
  const wheels: THREE.Object3D[] = []
  const frontWheelPivots: THREE.Group[] = []
  const tyreGeo = new THREE.CylinderGeometry(0.37, 0.37, 0.26, 28)
  tyreGeo.rotateZ(Math.PI / 2)
  const rimGeo = new THREE.CylinderGeometry(0.26, 0.26, 0.27, 24)
  rimGeo.rotateZ(Math.PI / 2)
  const spokeGeo = new THREE.BoxGeometry(0.28, 0.035, 0.46)
  const makeWheel = () => {
    const w = new THREE.Group()
    const tyre = new THREE.Mesh(tyreGeo, rubber)
    tyre.castShadow = true
    w.add(tyre)
    // R2 A2: hub + five spokes merged into one rim mesh per wheel.
    const rimParts: THREE.Mesh[] = [new THREE.Mesh(rimGeo, rim)]
    for (let i = 0; i < 5; i++) {
      const spoke = new THREE.Mesh(spokeGeo, rim)
      spoke.rotation.x = (i / 5) * Math.PI
      rimParts.push(spoke)
    }
    const rimGeos = rimParts.map(part => {
      part.updateMatrix()
      let geo: THREE.BufferGeometry = part.geometry.clone()
      if (geo.index) geo = geo.toNonIndexed()
      geo.applyMatrix4(part.matrix)
      return geo
    })
    const mergedRim = mergeGeometries(rimGeos, false)
    rimGeos.forEach(geo => geo.dispose())
    if (mergedRim) {
      w.add(new THREE.Mesh(mergedRim, rim))
    } else {
      rimParts.forEach(part => w.add(part))
    }
    return w
  }
  const axles: Array<[number, number, boolean]> = [[-0.92, -1.42, true], [0.92, -1.42, true], [-0.92, 1.38, false], [0.92, 1.38, false]]
  for (const [wx, wz, front] of axles) {
    const wheel = makeWheel()
    wheels.push(wheel)
    if (front) {
      const pivot = new THREE.Group()
      pivot.position.set(wx, 0.37, wz)
      pivot.add(wheel)
      group.add(pivot)
      frontWheelPivots.push(pivot)
    } else {
      wheel.position.set(wx, 0.37, wz)
      group.add(wheel)
    }
  }

  // Night headlight beams.
  const beams: THREE.SpotLight[] = []
  for (const sx of [-1, 1]) {
    const beam = new THREE.SpotLight(0xfff1d0, 0, 70, 0.5, 0.55, 1.6)
    beam.position.set(sx * 0.66, 0.7, -L / 2 + 0.1)
    beam.target.position.set(sx * 0.9, 0.2, -L / 2 - 22)
    beam.castShadow = false
    group.add(beam, beam.target)
    beams.push(beam)
  }

  let wheelSpin = 0
  let steerAngle = 0
  return {
    group, wheels, frontWheelPivots, brakeLights, headlightMaterial, beams,
    update({ speed, steer, braking, night, dt }) {
      wheelSpin += (speed / 0.37) * dt
      steerAngle += (-steer * 0.5 - steerAngle) * Math.min(1, dt * 10)
      for (const wheel of wheels) wheel.rotation.x = -wheelSpin
      for (const pivot of frontWheelPivots) pivot.rotation.y = steerAngle
      brakeLights.emissiveIntensity = braking ? 2.4 : 0.25 + night * 0.6
      headlightMaterial.emissiveIntensity = 0.2 + night * 2.2
      for (const beam of beams) beam.intensity = night * 260
    },
    dispose() {
      group.traverse(o => {
        const m = o as THREE.Mesh
        m.geometry?.dispose()
      })
      for (const mat of [paint, glass, rubber, rim, trim, chrome, brakeLights, headlightMaterial]) mat.dispose()
    },
  }
}

/** Compact SUV – higher ride height, larger wheels, roof rails. */
export function createSuvModel(paintColor = 0x1d4ed8): SuvModel {
  const group = new THREE.Group()
  group.name = 'player-suv'

  const paint = new THREE.MeshPhysicalMaterial({
    color: paintColor, metalness: 0.6, roughness: 0.3, clearcoat: 0.8, clearcoatRoughness: 0.1, envMapIntensity: 1.2,
  })
  const glass = new THREE.MeshPhysicalMaterial({
    color: 0x0a121c, metalness: 0.2, roughness: 0.04, transmission: 0, transparent: true, opacity: 0.8, envMapIntensity: 1.4,
  })
  const rubber = new THREE.MeshStandardMaterial({ color: 0x0c0d10, roughness: 0.92 })
  const rim = new THREE.MeshStandardMaterial({ color: 0xb9c4ce, metalness: 0.8, roughness: 0.2 })
  const trim = new THREE.MeshStandardMaterial({ color: 0x14161b, roughness: 0.5, metalness: 0.3 })
  const brakeLights = new THREE.MeshStandardMaterial({ color: 0x6b0a0a, emissive: 0xff1a1a, emissiveIntensity: 0.25, roughness: 0.3 })
  const headlightMaterial = new THREE.MeshStandardMaterial({ color: 0xf4f6ff, emissive: 0xfff4d6, emissiveIntensity: 0.2, roughness: 0.1 })

  const L = 4.9
  const H = 0.78
  const W = 2.05

  // Body: boxy SUV shape
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(W - 0.2, H, L - 0.4, 2, 2, 2),
    paint,
  )
  body.position.set(0, H / 2 + 0.25, 0)
  body.castShadow = true
  body.receiveShadow = true
  group.add(body)

  // Wheel arches
  const archGeo = new THREE.BoxGeometry(0.26, 0.3, 0.6, 1, 1, 1)
  for (const sx of [-1, 1]) {
    for (const sz of [-1.3, 1.3]) {
      const arch = new THREE.Mesh(archGeo, paint)
      arch.position.set(sx * (W / 2 - 0.14), H / 2 + 0.18, sz)
      arch.castShadow = true
      group.add(arch)
    }
  }

  // Roof rails
  const railGeo = new THREE.BoxGeometry(0.05, 0.05, L - 1, 1, 1, 4)
  for (const sx of [-1, 1]) {
    const rail = new THREE.Mesh(railGeo, trim)
    rail.position.set(sx * (W / 2 - 0.16), H + 0.1, 0)
    rail.castShadow = true
    group.add(rail)
  }
  const crossGeo = new THREE.BoxGeometry(W - 0.3, 0.05, 0.05)
  for (const sz of [-1.2, 0, 1.2]) {
    const cross = new THREE.Mesh(crossGeo, trim)
    cross.position.set(0, H + 0.125, sz)
    cross.castShadow = true
    group.add(cross)
  }

  // Greenhouse
  const cabinGeo = new THREE.BoxGeometry(W - 0.5, 0.6, 2.2)
  const cabinPos = cabinGeo.attributes.position
  for (let i = 0; i < cabinPos.count; i++) {
    const z = cabinPos.getZ(i)
    if (Math.abs(z) > 0.6) {
      cabinPos.setX(i, cabinPos.getX(i) * 0.88)
    }
  }
  cabinGeo.computeVertexNormals()
  const cabin = new THREE.Mesh(cabinGeo, glass)
  cabin.position.set(0, H + 0.35, 0.1)
  cabin.castShadow = true
  group.add(cabin)

  // Lamps
  const headGeo = new THREE.BoxGeometry(0.55, 0.14, 0.07)
  const tailGeo = new THREE.BoxGeometry(0.7, 0.12, 0.06)
  for (const sx of [-1, 1]) {
    const head = new THREE.Mesh(headGeo, headlightMaterial)
    head.position.set(sx * 0.72, H / 2 + 0.18, -L / 2 + 0.05)
    head.rotation.y = sx * 0.1
    const tail = new THREE.Mesh(tailGeo, brakeLights)
    tail.position.set(sx * 0.68, H / 2 + 0.2, L / 2 + 0.02)
    const mirror = new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.11, 0.17), paint)
    mirror.position.set(sx * (W / 2 - 0.02), H / 2 + 0.5, -0.6)
    group.add(head, tail, mirror)
  }

  // Wheels: larger than car
  const wheels: THREE.Object3D[] = []
  const frontWheelPivots: THREE.Group[] = []
  const tyreGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.28, 32)
  tyreGeo.rotateZ(Math.PI / 2)
  const rimGeo = new THREE.CylinderGeometry(0.3, 0.3, 0.29, 24)
  rimGeo.rotateZ(Math.PI / 2)
  const spokeGeo = new THREE.BoxGeometry(0.32, 0.04, 0.5)
  const makeWheel = () => {
    const w = new THREE.Group()
    const tyre = new THREE.Mesh(tyreGeo, rubber)
    const hub = new THREE.Mesh(rimGeo, rim)
    tyre.castShadow = true
    w.add(tyre, hub)
    for (let i = 0; i < 5; i++) {
      const spoke = new THREE.Mesh(spokeGeo, rim)
      spoke.rotation.x = (i / 5) * Math.PI
      w.add(spoke)
    }
    return w
  }
  const axles: Array<[number, number, boolean]> = [[-1.05, -1.55, true], [1.05, -1.55, true], [-1.05, 1.55, false], [1.05, 1.55, false]]
  for (const [wx, wz, front] of axles) {
    const wheel = makeWheel()
    wheels.push(wheel)
    if (front) {
      const pivot = new THREE.Group()
      pivot.position.set(wx, H / 2 + 0.25, wz)
      pivot.add(wheel)
      group.add(pivot)
      frontWheelPivots.push(pivot)
    } else {
      wheel.position.set(wx, H / 2 + 0.25, wz)
      group.add(wheel)
    }
  }

  // Night headlight beams
  const beams: THREE.SpotLight[] = []
  for (const sx of [-1, 1]) {
    const beam = new THREE.SpotLight(0xfff1d0, 0, 80, 0.5, 0.55, 1.6)
    beam.position.set(sx * 0.7, H / 2 + 0.2, -L / 2 + 0.15)
    beam.target.position.set(sx * 1.0, 0.2, -L / 2 - 24)
    beam.castShadow = false
    group.add(beam, beam.target)
    beams.push(beam)
  }

  let wheelSpin = 0
  let steerAngle = 0
  return {
    group, wheels, frontWheelPivots, brakeLights, headlightMaterial, beams,
    update({ speed, steer, braking, night, dt }) {
      wheelSpin += (speed / 0.42) * dt
      steerAngle += (-steer * 0.45 - steerAngle) * Math.min(1, dt * 10)
      for (const wheel of wheels) wheel.rotation.x = -wheelSpin
      for (const pivot of frontWheelPivots) pivot.rotation.y = steerAngle
      brakeLights.emissiveIntensity = braking ? 2.4 : 0.25 + night * 0.6
      headlightMaterial.emissiveIntensity = 0.2 + night * 2.2
      for (const beam of beams) beam.intensity = night * 260
    },
    dispose() {
      group.traverse(o => {
        const m = o as THREE.Mesh
        m.geometry?.dispose()
      })
      for (const mat of [paint, glass, rubber, rim, trim, brakeLights, headlightMaterial]) mat.dispose()
    },
  }
}

/** A motorcycle with frame, wheels and headlight. */
export function createMotorcycleModel(paintColor = 0x1d4ed8): MotorcycleModel {
  const group = new THREE.Group()
  group.name = 'player-motorcycle'

  const paint = new THREE.MeshPhysicalMaterial({
    color: paintColor, metalness: 0.8, roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 1.4,
  })
  const rubber = new THREE.MeshStandardMaterial({ color: 0x0c0d10, roughness: 0.92 })
  const rim = new THREE.MeshStandardMaterial({ color: 0xb9c4ce, metalness: 1, roughness: 0.15 })
  const trim = new THREE.MeshStandardMaterial({ color: 0x14161b, roughness: 0.6, metalness: 0.4 })
  const brakeLights = new THREE.MeshStandardMaterial({ color: 0x6b0a0a, emissive: 0xff1a1a, emissiveIntensity: 0.25, roughness: 0.3 })
  const headlightMaterial = new THREE.MeshStandardMaterial({ color: 0xf4f6ff, emissive: 0xfff4d6, emissiveIntensity: 0.3, roughness: 0.1 })

  const L = 2.1
  const H = 0.55
  const W = 0.85

  // Frame
  const frameGeo = new THREE.BoxGeometry(0.08, 0.35, L - 0.6)
  const frame = new THREE.Mesh(frameGeo, paint)
  frame.position.set(0, H + 0.1, 0)
  frame.castShadow = true
  group.add(frame)

  // Seat
  const seatGeo = new THREE.BoxGeometry(0.35, 0.1, 0.5)
  const seat = new THREE.Mesh(seatGeo, trim)
  seat.position.set(0, H + 0.3, 0.15)
  seat.castShadow = true
  group.add(seat)

  // Fuel tank
  const tankGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.4, 16)
  tankGeo.rotateZ(Math.PI / 2)
  const tank = new THREE.Mesh(tankGeo, paint)
  tank.position.set(0, H + 0.25, -0.25)
  tank.castShadow = true
  group.add(tank)

  // Engine
  const engineGeo = new THREE.BoxGeometry(0.3, 0.2, 0.35)
  const engine = new THREE.Mesh(engineGeo, trim)
  engine.position.set(0, H + 0.05, -0.55)
  engine.castShadow = true
  group.add(engine)

  // Exhaust
  const exhaustGeo = new THREE.CylinderGeometry(0.03, 0.03, 0.4, 12)
  const exhaust = new THREE.Mesh(exhaustGeo, trim)
  exhaust.rotation.z = Math.PI / 2
  exhaust.position.set(-0.18, H + 0.15, 0.6)
  group.add(exhaust)

  // Handlebars
  const barGeo = new THREE.BoxGeometry(0.5, 0.03, 0.05)
  const bars = new THREE.Mesh(barGeo, trim)
  bars.position.set(0, H + 0.55, -0.95)
  bars.castShadow = true
  group.add(bars)

  // Headlight
  const headlight = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.15, 0.05), headlightMaterial)
  headlight.position.set(0, H + 0.3, -1.05)
  group.add(headlight)

  // Taillight
  const taillight = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.08, 0.04), brakeLights)
  taillight.position.set(0, H + 0.25, 1.05)
  group.add(taillight)

  // Wheels
  const wheels: THREE.Object3D[] = []
  const frontWheelPivots: THREE.Group[] = []
  const tyreGeo = new THREE.CylinderGeometry(0.34, 0.34, 0.12, 24)
  tyreGeo.rotateZ(Math.PI / 2)
  const rimGeo = new THREE.CylinderGeometry(0.24, 0.24, 0.13, 16)
  rimGeo.rotateZ(Math.PI / 2)
  const makeWheel = () => {
    const w = new THREE.Group()
    const tyre = new THREE.Mesh(tyreGeo, rubber)
    const hub = new THREE.Mesh(rimGeo, rim)
    tyre.castShadow = true
    w.add(tyre, hub)
    return w
  }
  for (const [wx, wz] of [[-0.42, -0.6], [0.42, -0.6], [-0.42, 0.75], [0.42, 0.75]]) {
    const wheel = makeWheel()
    wheels.push(wheel)
    wheel.position.set(wx, H + 0.12, wz)
    group.add(wheel)
  }

  // Night headlight beam
  const beams: THREE.SpotLight[] = []
  const beam = new THREE.SpotLight(0xfff1d0, 0, 60, 0.4, 0.5, 1.5)
  beam.position.set(0, H + 0.3, -1.1)
  beam.target.position.set(0, 0.2, -1.1 - 20)
  beam.castShadow = false
  group.add(beam, beam.target)
  beams.push(beam)

  let wheelSpin = 0
  return {
    group, wheels, brakeLights, headlightMaterial, beams,
    update({ speed, steer, braking, night, dt }) {
      wheelSpin += (speed / 0.34) * dt
      for (const wheel of wheels) wheel.rotation.x = -wheelSpin
      brakeLights.emissiveIntensity = braking ? 2.4 : 0.25 + night * 0.6
      headlightMaterial.emissiveIntensity = 0.3 + night * 2
      for (const beam of beams) beam.intensity = night * 200
    },
    dispose() {
      group.traverse(o => {
        const m = o as THREE.Mesh
        m.geometry?.dispose()
      })
      for (const mat of [paint, rubber, rim, trim, brakeLights, headlightMaterial]) mat.dispose()
    },
  }
}
