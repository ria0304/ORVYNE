import * as THREE from 'three'
import { SURFACE_DUST_COLOR, type FootstepSurface } from './footsteps'
import type { Season } from '../../lib/environment'

/**
 * Ambient particle systems (extracted from WorldCanvas in Pack 11):
 * footstep dust puffs (Pack 4) and seasonal falling particles —
 * blossom, pollen, leaves, snow (Pack 7). Fixed-size recycled pools:
 * zero allocation per frame in steady state.
 */

const DUST_N = 90
const SEASONAL_N = 160

const SEASON_FX: Record<Season, { color: number; opacity: number; fall: number }> = {
  spring: { color: 0xf2b8c6, opacity: 0.85, fall: 0.55 },
  summer: { color: 0xe8d98a, opacity: 0.3, fall: 0.18 },
  autumn: { color: 0xd9822b, opacity: 0.9, fall: 0.75 },
  winter: { color: 0xffffff, opacity: 0.95, fall: 0.85 },
}

/**
 * Soft radial sprite generated in code (no image files) so blossom, pollen,
 * leaves and dust read as soft motes instead of hard square points.
 */
function softDotTexture(): THREE.Texture | null {
  const canvas = globalThis.document?.createElement?.('canvas')
  if (!canvas) return null
  canvas.width = 32
  canvas.height = 32
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const gradient = ctx.createRadialGradient(16, 16, 0, 16, 16, 16)
  gradient.addColorStop(0, 'rgba(255,255,255,1)')
  gradient.addColorStop(0.55, 'rgba(255,255,255,0.85)')
  gradient.addColorStop(1, 'rgba(255,255,255,0)')
  ctx.fillStyle = gradient
  ctx.fillRect(0, 0, 32, 32)
  const texture = new THREE.CanvasTexture(canvas)
  texture.needsUpdate = true
  return texture
}

export class AmbientFx {
  private dustPos = new Float32Array(DUST_N * 3).fill(-10)
  private dustVel = new Float32Array(DUST_N * 3)
  private dustLife = new Float32Array(DUST_N)
  private dustCursor = 0
  /** Live dust particles; skips the pool scan entirely when none are alive. */
  private dustAlive = 0
  private dustGeo = new THREE.BufferGeometry()
  private dustMat: THREE.PointsMaterial
  private seasonalPos = new Float32Array(SEASONAL_N * 3)
  private seasonalSpeed = new Float32Array(SEASONAL_N)
  private seasonalGeo = new THREE.BufferGeometry()
  private seasonalMat: THREE.PointsMaterial
  private lastSeason = ''

  constructor(scene: THREE.Scene) {
    const sprite = softDotTexture()
    this.dustGeo.setAttribute('position', new THREE.BufferAttribute(this.dustPos, 3))
    this.dustMat = new THREE.PointsMaterial({
      color: SURFACE_DUST_COLOR.pavement, size: 0.09, transparent: true, opacity: 0.5,
      depthWrite: false, sizeAttenuation: true, map: sprite ?? null,
    })
    const dust = new THREE.Points(this.dustGeo, this.dustMat)
    dust.frustumCulled = false
    scene.add(dust)

    for (let i = 0; i < SEASONAL_N; i++) {
      this.seasonalPos[i * 3] = (Math.random() - 0.5) * 28
      this.seasonalPos[i * 3 + 1] = Math.random() * 9
      this.seasonalPos[i * 3 + 2] = -30 + Math.random() * 46
      this.seasonalSpeed[i] = 0.4 + Math.random() * 0.9
    }
    this.seasonalGeo.setAttribute('position', new THREE.BufferAttribute(this.seasonalPos, 3))
    this.seasonalMat = new THREE.PointsMaterial({
      color: 0xf2b8c6, size: 0.13, transparent: true, opacity: 0.85, depthWrite: false,
      sizeAttenuation: true, map: sprite ?? null,
    })
    const points = new THREE.Points(this.seasonalGeo, this.seasonalMat)
    points.frustumCulled = false
    scene.add(points)
  }

  spawnDust(x: number, z: number, surface: FootstepSurface): void {
    this.dustMat.color.setHex(SURFACE_DUST_COLOR[surface])
    for (let n = 0; n < 2; n++) {
      const i = this.dustCursor
      this.dustCursor = (this.dustCursor + 1) % DUST_N
      if (this.dustLife[i] <= 0) this.dustAlive += 1
      this.dustPos[i * 3] = x + (Math.random() - 0.5) * 0.22
      this.dustPos[i * 3 + 1] = 0.06
      this.dustPos[i * 3 + 2] = z + (Math.random() - 0.5) * 0.22
      this.dustVel[i * 3] = (Math.random() - 0.5) * 0.35
      this.dustVel[i * 3 + 1] = 0.35 + Math.random() * 0.3
      this.dustVel[i * 3 + 2] = (Math.random() - 0.5) * 0.35
      this.dustLife[i] = 0.55
    }
  }

  update(dt: number, elapsed: number, season: Season): void {
    const safeDt = Math.max(0, Math.min(0.1, dt))
    if (this.dustAlive > 0) {
      for (let i = 0; i < DUST_N; i++) {
        if (this.dustLife[i] <= 0) continue
        this.dustLife[i] -= safeDt
        if (this.dustLife[i] <= 0) {
          this.dustAlive = Math.max(0, this.dustAlive - 1)
          this.dustPos[i * 3 + 1] = -5
          continue
        }
        this.dustPos[i * 3] += this.dustVel[i * 3] * safeDt
        this.dustPos[i * 3 + 1] += this.dustVel[i * 3 + 1] * safeDt
        this.dustPos[i * 3 + 2] += this.dustVel[i * 3 + 2] * safeDt
        this.dustVel[i * 3 + 1] -= 0.25 * safeDt
      }
      this.dustGeo.getAttribute('position').needsUpdate = true
    }

    if (season !== this.lastSeason) {
      this.lastSeason = season
      const fx = SEASON_FX[season]
      this.seasonalMat.color.setHex(fx.color)
      this.seasonalMat.opacity = fx.opacity
      this.seasonalMat.userData.fall = fx.fall
    }
    const fall = (this.seasonalMat.userData.fall as number | undefined) ?? 0.6
    for (let i = 0; i < SEASONAL_N; i++) {
      this.seasonalPos[i * 3 + 1] -= fall * this.seasonalSpeed[i] * safeDt
      this.seasonalPos[i * 3] += Math.sin(elapsed * 0.7 + i) * 0.12 * safeDt
      if (this.seasonalPos[i * 3 + 1] < 0) this.seasonalPos[i * 3 + 1] = 9
    }
    this.seasonalGeo.getAttribute('position').needsUpdate = true
  }

  dispose(): void {
    this.dustMat.map?.dispose()
    this.seasonalMat.map?.dispose()
    this.dustGeo.dispose()
    this.dustMat.dispose()
    this.seasonalGeo.dispose()
    this.seasonalMat.dispose()
  }
}
