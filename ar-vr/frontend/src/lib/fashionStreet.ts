import * as THREE from 'three'
import type { CityBlock, CityLot, CityPlan } from './city'
import type { DistrictVenue } from './district'
import type { WallCollider } from './collision'
import { buildStreetShop, isShopFront, SHOP_DEPTH } from './streetShops'

/**
 * Fashion-street dressing for the city: neon boutique signs, awnings, lit shop windows with mannequins and rooftop
 * campaign billboards. Street-level GTA atmosphere, but the content is fashion retail.
 */

export type FrontFace = 'east' | 'west' | 'north' | 'south'
export interface Frontage { lot: CityLot; face: FrontFace; /** Face centre on the street side. */ x: number; z: number; width: number; yaw: number; /** Free pavement between the building face and the road edge, metres. */ gap: number }

export const BRANDS = ['ATELIER', 'NOIR', 'VELOUR', 'MAISON 47', 'DRIP LAB', 'SILK ROAD', 'UNION', 'HALO', 'ÉCLAT', 'STUDIO 9', 'KINETIC', 'LUNE']
export const CAMPAIGNS = ['NEW SEASON', 'STREET / COUTURE', 'WEAR YOUR WORLD', 'AFTER DARK', 'LIMITED DROP', 'RUNWAY LIVE']
const NEON = [0xff2d95, 0x22d3ee, 0xa78bfa, 0xfacc15, 0x34d399, 0xfb7185, 0xff6b6b, 0x4ecdc4]
const AWNING = [0x111827, 0x7f1d1d, 0x1e3a5f, 0x3f3f46, 0x14532d, 0x581c87, 0x2d3436, 0x7d8a8d]
const OUTFIT = [0xe11d48, 0x2563eb, 0x111827, 0xf5f5f4, 0xf59e0b, 0x7c3aed, 0x10b981, 0x6c5ce7, 0xa29bfe, 0x23283a]

const SIDEWALK_REACH = 6
const SHOP_HEIGHT_SIGN = 4.3
const MIN_FACE = 6

/** Which lots touch a street, and which way they face. Pure so it can be tested without a renderer. */
export function planFrontages(plan: Pick<CityPlan, 'lots' | 'blocks'>, max = 60): Frontage[] {
  const out: Frontage[] = []
  const blockOf = (lot: CityLot): CityBlock | undefined =>
    plan.blocks.find(b => b.kind === 'built' && lot.cx >= b.x0 && lot.cx <= b.x1 && lot.cz >= b.z0 && lot.cz <= b.z1)
  for (const lot of plan.lots) {
    if (lot.kind === 'landmark' || lot.kind === 'tower' && lot.h > 60) continue
    const b = blockOf(lot)
    if (!b) continue
    const gaps: Array<[FrontFace, number]> = [
      ['west', lot.cx - lot.w / 2 - b.x0], ['east', b.x1 - (lot.cx + lot.w / 2)],
      ['north', lot.cz - lot.d / 2 - b.z0], ['south', b.z1 - (lot.cz + lot.d / 2)],
    ]
    gaps.sort((a, c) => a[1] - c[1])
    const [face, gap] = gaps[0]
    if (gap > SIDEWALK_REACH) continue
    const alongX = face === 'north' || face === 'south'
    const width = alongX ? lot.w : lot.d
    if (width < MIN_FACE) continue
    const x = face === 'west' ? lot.cx - lot.w / 2 : face === 'east' ? lot.cx + lot.w / 2 : lot.cx
    const z = face === 'north' ? lot.cz - lot.d / 2 : face === 'south' ? lot.cz + lot.d / 2 : lot.cz
    // Plane normal +Z rotated by yaw must point away from the building.
    const yaw = face === 'south' ? 0 : face === 'north' ? Math.PI : face === 'east' ? Math.PI / 2 : -Math.PI / 2
    out.push({ lot, face, x, z, width, yaw, gap })
    if (out.length >= max) break
  }
  return out
}

function canvasTexture(draw: (g: CanvasRenderingContext2D, w: number, h: number) => void, w: number, h: number): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const g = canvas.getContext('2d')
  if (!g) return null
  draw(g, w, h)
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.anisotropy = 8
  return tex
}

const hex = (n: number) => `#${n.toString(16).padStart(6, '0')}`

function neonSignTexture(text: string, color: number) {
  return canvasTexture((g, w, h) => {
    g.fillStyle = '#05060a'; g.fillRect(0, 0, w, h)
    g.font = `700 ${h * 0.5}px "Helvetica Neue", Arial, sans-serif`
    g.textAlign = 'center'; g.textBaseline = 'middle'
    g.shadowColor = hex(color); g.shadowBlur = 28
    g.fillStyle = hex(color)
    g.fillText(text, w / 2, h / 2)
    g.shadowBlur = 6; g.fillStyle = '#ffffff'; g.fillText(text, w / 2, h / 2)
  }, 512, 128)
}

function billboardTexture(text: string, a: number, b: number) {
  return canvasTexture((g, w, h) => {
    const grad = g.createLinearGradient(0, 0, w, h)
    grad.addColorStop(0, hex(a)); grad.addColorStop(1, hex(b))
    g.fillStyle = grad; g.fillRect(0, 0, w, h)
    // Abstract editorial figure: tall silhouette and drape.
    g.fillStyle = 'rgba(0,0,0,0.55)'
    g.beginPath(); g.ellipse(w * 0.68, h * 0.26, w * 0.05, h * 0.07, 0, 0, Math.PI * 2); g.fill()
    g.beginPath(); g.moveTo(w * 0.62, h * 0.34); g.lineTo(w * 0.74, h * 0.34); g.lineTo(w * 0.86, h); g.lineTo(w * 0.5, h); g.closePath(); g.fill()
    g.fillStyle = '#fff'
    g.font = `800 ${w * 0.1}px "Helvetica Neue", Arial, sans-serif`
    g.textAlign = 'left'; g.textBaseline = 'top'
    text.split(' ').forEach((word, i) => g.fillText(word, w * 0.06, h * 0.08 + i * w * 0.11))
    g.font = `500 ${w * 0.04}px "Helvetica Neue", Arial, sans-serif`
    g.fillText('ORVYNE', w * 0.06, h * 0.9)
  }, 384, 512)
}

export interface FashionStreet {
  group: THREE.Group
  frontages: Frontage[]
  /** Walk-in boutiques: each opens the wardrobe or fitting-room station when the player presses E inside. */
  venues: DistrictVenue[]
  colliders: WallCollider[]
  /** Neon and shop windows glow after dusk. */
  update(daylight: number, elapsed: number): void
  dispose(): void
}

export function createFashionStreet(plan: Pick<CityPlan, 'lots' | 'blocks'>, rng: () => number): FashionStreet {
  const group = new THREE.Group()
  group.name = 'fashion-street'
  const frontages = planFrontages(plan)
  const venues: DistrictVenue[] = []
  const colliders: WallCollider[] = []
  const shopStations: DistrictVenue['station'][] = ['wardrobe', 'wardrobe', 'fitting-room']
  let shopCount = 0
  const disposables: Array<{ dispose(): void }> = []
  const glowing: Array<{ mat: THREE.MeshStandardMaterial; base: number; flicker: boolean; phase: number }> = []

  const glassGeo = new THREE.PlaneGeometry(1, 1)
  const mannequinBody = new THREE.CylinderGeometry(0.17, 0.26, 1.15, 10)
  const mannequinHead = new THREE.SphereGeometry(0.1, 10, 8)
  const standGeo = new THREE.CylinderGeometry(0.28, 0.3, 0.05, 12)
  const awningGeo = new THREE.BoxGeometry(1, 0.08, 1.4)
  const frameMat = new THREE.MeshStandardMaterial({ color: 0x0b0d12, roughness: 0.5, metalness: 0.6 })
  const skinMat = new THREE.MeshStandardMaterial({ color: 0xe7e5e4, roughness: 0.35 })
  disposables.push(glassGeo, mannequinBody, mannequinHead, standGeo, awningGeo, frameMat, skinMat)

  frontages.forEach((f, i) => {
    const holder = new THREE.Group()
    holder.position.set(f.x, 0, f.z)
    holder.rotation.y = f.yaw
    const w = Math.min(f.width - 1, 14)
    const brand = BRANDS[(i * 5 + Math.floor(rng() * 3)) % BRANDS.length]
    const neon = NEON[i % NEON.length]
    const MAX_SHOPS = 36
  const shop = isShopFront(f) && shopCount < MAX_SHOPS
    if (shop) {
      const built = buildStreetShop(f, shopCount, brand, neon, rng, shopStations[shopCount % shopStations.length])
      shopCount++
      group.add(built.group)
      venues.push(built.venue)
      colliders.push(...built.colliders)
      disposables.push(built)
      const stex = neonSignTexture(brand, neon)
      if (stex) disposables.push(stex)
      const smat = new THREE.MeshStandardMaterial({ color: 0xffffff, map: stex ?? null, emissive: stex ? 0xffffff : neon, emissiveMap: stex ?? null, emissiveIntensity: 0, roughness: 0.4 })
      disposables.push(smat)
      const sw = Math.min(w * 0.6, 5)
      const board = new THREE.Mesh(glassGeo, smat)
      board.scale.set(sw, sw / 4, 1)
      board.position.set(0, SHOP_HEIGHT_SIGN, SHOP_DEPTH + 0.1)
      holder.add(board)
      glowing.push({ mat: smat, base: 1.6, flicker: i % 4 === 0, phase: rng() * 10 })
      group.add(holder)
      return
    }

    // Shop window: warm-lit glass with mannequins behind it.
    const windowMat = new THREE.MeshStandardMaterial({ color: 0x1b1712, emissive: 0xffd9a0, emissiveIntensity: 0, roughness: 0.08, metalness: 0.2, transparent: true, opacity: 0.9 })
    const glass = new THREE.Mesh(glassGeo, windowMat)
    glass.scale.set(w * 0.8, 2.5, 1)
    glass.position.set(0, 1.5, 0.04)
    holder.add(glass)
    glowing.push({ mat: windowMat, base: 0.9, flicker: false, phase: i })
    const frame = new THREE.Mesh(new THREE.BoxGeometry(w * 0.82, 0.12, 0.12), frameMat)
    frame.position.set(0, 0.22, 0.05)
    holder.add(frame)
    disposables.push(frame.geometry)

    const count = Math.max(2, Math.min(5, Math.floor(w / 2.4)))
    for (let m = 0; m < count; m++) {
      const mx = (m - (count - 1) / 2) * (w * 0.7 / count)
      const garment = new THREE.MeshStandardMaterial({ color: OUTFIT[(i + m) % OUTFIT.length], roughness: 0.75 })
      disposables.push(garment)
      const body = new THREE.Mesh(mannequinBody, garment); body.position.set(mx, 1.35, 0.55)
      const head = new THREE.Mesh(mannequinHead, skinMat); head.position.set(mx, 2.05, 0.55)
      const stand = new THREE.Mesh(standGeo, frameMat); stand.position.set(mx, 0.65, 0.55)
      holder.add(body, head, stand)
    }

    // Awning over the entrance.
    const awnMat = new THREE.MeshStandardMaterial({ color: AWNING[i % AWNING.length], roughness: 0.85 })
    disposables.push(awnMat)
    const awning = new THREE.Mesh(awningGeo, awnMat)
    awning.scale.set(w, 1, 1)
    awning.position.set(0, 3.0, 0.7)
    awning.rotation.x = 0.28
    awning.castShadow = true
    holder.add(awning)

    // Neon sign above the awning.
    const tex = neonSignTexture(brand, neon)
    if (tex) disposables.push(tex)
    const signMat = new THREE.MeshStandardMaterial({
      color: 0xffffff, map: tex ?? null, emissive: tex ? 0xffffff : neon, emissiveMap: tex ?? null, emissiveIntensity: 0, roughness: 0.4,
    })
    disposables.push(signMat)
    const sign = new THREE.Mesh(glassGeo, signMat)
    const signW = Math.min(w * 0.7, 6)
    sign.scale.set(signW, signW / 4, 1)
    sign.position.set(0, 4.1, 0.12)
    holder.add(sign)
    glowing.push({ mat: signMat, base: 1.6, flicker: i % 4 === 0, phase: rng() * 10 })

    group.add(holder)
  })

  // Rooftop campaign billboards on taller buildings facing the street.
  const towers = frontages.filter(f => f.lot.h >= 14).slice(0, 10)
  towers.forEach((f, i) => {
    const text = CAMPAIGNS[i % CAMPAIGNS.length]
    const tex = billboardTexture(text, NEON[(i + 2) % NEON.length], NEON[(i + 4) % NEON.length])
    if (tex) disposables.push(tex)
    const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, map: tex ?? null, emissive: tex ? 0xffffff : NEON[i % NEON.length], emissiveMap: tex ?? null, emissiveIntensity: 0.15, roughness: 0.5 })
    disposables.push(mat)
    const board = new THREE.Mesh(new THREE.PlaneGeometry(6, 8), mat)
    disposables.push(board.geometry)
    board.position.set(f.x, f.lot.h + 4.3, f.z)
    board.rotation.y = f.yaw
    // Offset slightly out from the facade and push forward by the face normal.
    const nx = Math.sin(f.yaw), nz = Math.cos(f.yaw)
    board.position.x += nx * 0.4; board.position.z += nz * 0.4
    const leg = new THREE.Mesh(new THREE.BoxGeometry(0.3, 1.2, 0.3), frameMat)
    leg.position.set(board.position.x - nx * 0.2, f.lot.h + 0.6, board.position.z - nz * 0.2)
    group.add(board, leg)
    glowing.push({ mat, base: 0.9, flicker: false, phase: i })
  })

  return {
    group,
    frontages,
    venues,
    colliders,
    update(daylight, elapsed) {
      const dusk = Math.min(1, Math.max(0, 1 - daylight * 1.4))
      for (const g of glowing) {
        const flick = g.flicker ? (Math.sin(elapsed * 23 + g.phase) > 0.92 ? 0.3 : 1) : 1
        g.mat.emissiveIntensity = (0.08 + g.base * dusk) * flick
      }
    },
    dispose() {
      disposables.forEach(d => d.dispose())
      glowing.forEach(g => g.mat.dispose())
    },
  }
}
