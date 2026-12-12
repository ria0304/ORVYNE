import * as THREE from 'three'

/** Lit shop windows, window displays and a lettered sign for a district venue.
 *  Everything sits flat on the facade, so colliders and walking routes are unchanged. */

const FRONT = 2.29 // just proud of the front wall
const SIGN_Y = 3.1

function mesh(parent: THREE.Object3D, geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number) {
  const item = new THREE.Mesh(geometry, material)
  item.position.set(x, y, z)
  parent.add(item)
  return item
}

/** Sign text needs a canvas; returns null where there is none (unit tests). */
function lettering(label: string): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = 1024
  canvas.height = 128
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.fillStyle = '#14121a'
  ctx.fillRect(0, 0, 1024, 128)
  ctx.fillStyle = '#f4ecdd'
  ctx.font = '600 64px Fraunces, Georgia, serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(label, 512, 68, 970)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  return texture
}

export function decorateStorefront(
  body: THREE.Group,
  venue: { id: string; label: string; accent: THREE.ColorRepresentation },
): THREE.Texture[] {
  const facade = new THREE.Group()
  facade.name = `storefront:${venue.id}`
  const glow = new THREE.MeshStandardMaterial({ color: 0xf6e3bd, emissive: 0xd9a95f, emissiveIntensity: 0.45, roughness: 0.3 })
  const frame = new THREE.MeshStandardMaterial({ color: 0x14121a, metalness: 0.4, roughness: 0.5 })
  const accent = new THREE.MeshStandardMaterial({ color: venue.accent, metalness: 0.6, roughness: 0.35 })

  for (const x of [-1.7, 1.7]) {
    mesh(facade, new THREE.BoxGeometry(1.5, 1.9, 0.04), frame, x, 1.35, FRONT)
    mesh(facade, new THREE.BoxGeometry(1.34, 1.74, 0.03), glow, x, 1.35, FRONT + 0.025)
    mesh(facade, new THREE.BoxGeometry(1.6, 0.12, 0.22), accent, x, 2.42, FRONT + 0.09) // awning
    const z = FRONT + 0.1
    if (venue.id === 'tryon-studio') {
      // dress form on a stand
      mesh(facade, new THREE.CylinderGeometry(0.02, 0.02, 0.5, 6), frame, x, 0.75, z)
      mesh(facade, new THREE.ConeGeometry(0.34, 0.7, 14), accent, x, 1.25, z).scale.z = 0.25
      mesh(facade, new THREE.SphereGeometry(0.17, 14, 10), accent, x, 1.7, z).scale.z = 0.4
    } else if (venue.id === 'velaris-atelier') {
      // ring and gemstone on a plinth
      mesh(facade, new THREE.BoxGeometry(0.5, 0.5, 0.12), frame, x, 0.75, z)
      mesh(facade, new THREE.TorusGeometry(0.2, 0.04, 8, 24), accent, x, 1.3, z)
      mesh(facade, new THREE.OctahedronGeometry(0.11), accent, x, 1.58, z)
    } else {
      // crafted vessels on a shelf
      mesh(facade, new THREE.BoxGeometry(1.1, 0.06, 0.16), frame, x, 1.0, z)
      for (const [dx, h] of [[-0.32, 0.3], [0, 0.48], [0.32, 0.22]]) {
        mesh(facade, new THREE.CylinderGeometry(0.07, 0.12, h, 12), accent, x + dx, 1.03 + h / 2, z).scale.z = 0.5
      }
    }
  }

  const textures: THREE.Texture[] = []
  const text = lettering(venue.label)
  if (text) {
    textures.push(text)
    mesh(facade, new THREE.PlaneGeometry(3.6, 0.4), new THREE.MeshBasicMaterial({ map: text }), 0, SIGN_Y, 2.36)
  }
  body.add(facade)
  return textures
}
