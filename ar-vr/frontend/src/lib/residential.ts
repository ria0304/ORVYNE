import * as THREE from 'three'
import type { WallCollider } from './collision'

/**
 * ORVYNE Lane: a walkable residential street of neighbouring houses beyond the
 * public plaza. Houses are individual low-poly homes with porches, driveways,
 * mailboxes, house numbers, streetlights and trees. Other residents' homes are
 * exteriors only; the signed-in user's private interior is the generated home
 * they start in. The assigned lot is highlighted as the user's address.
 */
export interface ResidentialLaneOptions {
  minClear: number
  limit: number
  assignedLot?: number
  lotCount?: number
}

export interface ResidentialLane {
  group: THREE.Group
  colliders: WallCollider[]
  lotCentres: Array<{ lotIndex: number; x: number; z: number; address: string }>
  textures: THREE.Texture[]
}

const WALL_TINTS = [0xe7dfd2, 0xd9e2e8, 0xe8d8d0, 0xd8e2d4, 0xe4dcc8, 0xd6dbe7]
const ROOF_TINTS = [0x6b4f3a, 0x4f5560, 0x5a4a42, 0x3f4a44, 0x5c5147, 0x4b4657]

function signTexture(text: string, background = '#0f172a', foreground = '#e2e8f0'): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 96
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.fillStyle = background
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.strokeStyle = '#38bdf8'
  ctx.lineWidth = 6
  ctx.strokeRect(3, 3, canvas.width - 6, canvas.height - 6)
  ctx.fillStyle = foreground
  ctx.font = 'bold 42px system-ui, sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, canvas.width / 2, canvas.height / 2)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

export function createResidentialLane(opts: ResidentialLaneOptions): ResidentialLane {
  const group = new THREE.Group()
  group.name = 'orvyne-lane'
  const colliders: WallCollider[] = []
  const textures: THREE.Texture[] = []
  const lotCentres: ResidentialLane['lotCentres'] = []
  const lotCount = opts.lotCount ?? 12
  const perRow = Math.ceil(lotCount / 2)
  const spacing = 5.4
  const roadZ = opts.minClear * 1.5 + 2.2
  const nearZ = roadZ - 3.6
  const farZ = roadZ + 3.6
  const depth = 4.6
  const width = 4.2
  const xStart = -((perRow - 1) / 2) * spacing

  const roadMat = new THREE.MeshStandardMaterial({ color: 0x1b202a, roughness: 0.94 })
  const walkMat = new THREE.MeshStandardMaterial({ color: 0x3a4354, roughness: 0.9 })
  const grassMat = new THREE.MeshStandardMaterial({ color: 0x2f4f3a, roughness: 1 })
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5c4033, roughness: 0.9 })
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x2d6a4f, roughness: 0.85 })
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.5 })

  const laneLength = perRow * spacing + 8
  const road = new THREE.Mesh(new THREE.BoxGeometry(laneLength, 0.04, 6.4), roadMat)
  road.position.set(0, 0.01, roadZ)
  road.receiveShadow = true
  group.add(road)
  for (const side of [-1, 1]) {
    const sidewalk = new THREE.Mesh(new THREE.BoxGeometry(laneLength, 0.06, 1.6), walkMat)
    sidewalk.position.set(0, 0.03, roadZ + side * 4.0)
    sidewalk.receiveShadow = true
    group.add(sidewalk)
  }
  const grass = new THREE.Mesh(new THREE.PlaneGeometry(laneLength + 20, 20), grassMat)
  grass.rotation.x = -Math.PI / 2
  grass.position.set(0, -0.03, roadZ + (nearZ + farZ) / 2 - roadZ)
  grass.receiveShadow = true
  group.add(grass)

  const addHouse = (lotIndex: number, x: number, z: number, facing: -1 | 1, assigned: boolean) => {
    const house = new THREE.Group()
    house.name = `residential-lot-${lotIndex}`
    house.position.set(x, 0, z)
    const wallTint = WALL_TINTS[lotIndex % WALL_TINTS.length]
    const roofTint = ROOF_TINTS[lotIndex % ROOF_TINTS.length]
    const wallMat = new THREE.MeshStandardMaterial({ color: wallTint, roughness: 0.82 })
    const roofMat = new THREE.MeshStandardMaterial({ color: roofTint, roughness: 0.78 })
    const trimMat = new THREE.MeshStandardMaterial({ color: assigned ? 0x38bdf8 : 0x475569, emissive: assigned ? 0x38bdf8 : 0x000000, emissiveIntensity: assigned ? 0.5 : 0 })

    const body = new THREE.Mesh(new THREE.BoxGeometry(width, 2.9, depth), wallMat)
    body.position.set(0, 1.45, 0)
    body.castShadow = true
    body.receiveShadow = true
    house.add(body)

    const roof = new THREE.Mesh(new THREE.ConeGeometry(width * 0.78, 1.9, 4), roofMat)
    roof.rotation.y = Math.PI / 4
    roof.position.set(0, 3.85, 0)
    roof.castShadow = true
    house.add(roof)

    const frontZ = facing * (depth / 2 + 0.03)
    const door = new THREE.Mesh(new THREE.BoxGeometry(1.0, 2.05, 0.12), trimMat)
    door.position.set(-0.55, 1.02, frontZ)
    house.add(door)
    const porch = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.16, 1.2), new THREE.MeshStandardMaterial({ color: 0x6b7280, roughness: 0.9 }))
    porch.position.set(-0.55, 0.08, facing * (depth / 2 + 0.62))
    house.add(porch)

    const windowMat = new THREE.MeshStandardMaterial({
      color: 0x9ed0ff, emissive: 0x6aa9d8, emissiveIntensity: 0.35, roughness: 0.35, metalness: 0.1,
    })
    for (const wx of [0.85, 1.55]) {
      const win = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.85, 0.08), windowMat)
      win.position.set(wx, 1.55, frontZ)
      house.add(win)
    }

    const drive = new THREE.Mesh(new THREE.BoxGeometry(2.0, 0.05, 4.6), new THREE.MeshStandardMaterial({ color: 0x555f6d, roughness: 0.95 }))
    drive.position.set(1.45, 0.02, facing * (depth / 2 + 2.3))
    house.add(drive)

    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.05, 1.0, 6), poleMat)
    post.position.set(-1.9, 0.5, facing * (depth / 2 + 0.5))
    const box = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.24, 0.42), new THREE.MeshStandardMaterial({ color: assigned ? 0x38bdf8 : 0x64748b, metalness: 0.3 }))
    box.position.set(-1.9, 1.08, facing * (depth / 2 + 0.5))
    house.add(post, box)

    const plaqueTexture = signTexture(assigned ? 'YOUR HOME' : `${lotIndex + 1}`, assigned ? '#0b2a3a' : '#0f172a', assigned ? '#7dd3fc' : '#e2e8f0')
    if (plaqueTexture) {
      textures.push(plaqueTexture)
      const plaque = new THREE.Mesh(
        new THREE.PlaneGeometry(1.4, 0.52),
        new THREE.MeshBasicMaterial({ map: plaqueTexture, transparent: true }),
      )
      plaque.position.set(0, 2.55, frontZ + facing * 0.07)
      if (facing < 0) plaque.rotation.y = Math.PI
      house.add(plaque)
    }

    if (assigned) {
      const glow = new THREE.Mesh(
        new THREE.RingGeometry(2.6, 3.0, 40),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.5, side: THREE.DoubleSide }),
      )
      glow.rotation.x = -Math.PI / 2
      glow.position.set(0, 0.04, facing * (depth / 2 + 1.8))
      house.add(glow)
      const labelTexture = signTexture('Your home', '#0b2a3a', '#7dd3fc')
      if (labelTexture) {
        textures.push(labelTexture)
        const label = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 1.2), new THREE.MeshBasicMaterial({ map: labelTexture, transparent: true }))
        label.position.set(0, 4.95, 0)
        label.rotation.y = facing < 0 ? Math.PI : 0
        house.add(label)
      }
    }

    group.add(house)
    lotCentres.push({ lotIndex, x, z, address: `${lotIndex + 1} Orvyne Lane` })
    colliders.push({ ax: x - width / 2, az: z - depth / 2, bx: x + width / 2, bz: z - depth / 2, r: 0.16 })
    colliders.push({ ax: x - width / 2, az: z + depth / 2, bx: x + width / 2, bz: z + depth / 2, r: 0.16 })
    colliders.push({ ax: x - width / 2, az: z - depth / 2, bx: x - width / 2, bz: z + depth / 2, r: 0.16 })
    colliders.push({ ax: x + width / 2, az: z - depth / 2, bx: x + width / 2, bz: z + depth / 2, r: 0.16 })
  }

  for (let lot = 0; lot < lotCount; lot++) {
    const row = lot < perRow ? 0 : 1
    const col = lot % perRow
    const x = xStart + col * spacing
    const z = row === 0 ? nearZ : farZ
    const facing: -1 | 1 = row === 0 ? 1 : -1
    addHouse(lot, x, z, facing, opts.assignedLot === lot)
  }

  for (let i = 0; i < perRow; i += 2) {
    const x = xStart + i * spacing - spacing * 0.5
    for (const z of [nearZ - 0.4, farZ + 0.4]) {
      const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.14, 0.2, 2.0, 7), trunkMat)
      trunk.position.set(x, 1.0, z)
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.0, 2.0, 7), leafMat)
      canopy.position.set(x, 2.6, z)
      canopy.castShadow = true
      group.add(trunk, canopy)
      colliders.push({ ax: x, az: z, bx: x, bz: z, r: 0.25 })
    }
    for (const z of [roadZ - 2.7, roadZ + 2.7]) {
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 3.4, 7), poleMat)
      pole.position.set(x, 1.7, z)
      const bulb = new THREE.Mesh(
        new THREE.SphereGeometry(0.16, 10, 10),
        new THREE.MeshStandardMaterial({ color: 0xfde68a, emissive: 0xf59e0b, emissiveIntensity: 0.7 }),
      )
      bulb.position.set(x, 3.5, z)
      group.add(pole, bulb)
      colliders.push({ ax: x, az: z, bx: x, bz: z, r: 0.12 })
    }
  }

  const streetSignTexture = signTexture('ORVYNE LANE', '#0b1220', '#7dd3fc')
  if (streetSignTexture) {
    textures.push(streetSignTexture)
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 0.98), new THREE.MeshBasicMaterial({ map: streetSignTexture, transparent: true }))
    sign.position.set(xStart - 3.0, 2.4, roadZ)
    group.add(sign)
  }

  return { group, colliders, lotCentres, textures }
}
