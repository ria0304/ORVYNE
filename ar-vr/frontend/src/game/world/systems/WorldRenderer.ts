/**
 * World renderer (extracted from WorldCanvas): owns the THREE scene, camera,
 * WebGL renderer, the graphics-tier pipeline and resize handling. WorldCanvas
 * builds layout/entities into `scene` and calls `render(dt)` per frame.
 */
import * as THREE from 'three'
import { RenderPipeline } from '../rendererPipeline'
import { loadHdriEnvironment } from '../renderSetup'
import type { EffectiveTier, ResolvedQuality } from '../quality'

export class WorldRenderer {
  readonly scene = new THREE.Scene()
  readonly camera: THREE.PerspectiveCamera
  readonly renderer: THREE.WebGLRenderer
  readonly pipeline: RenderPipeline
  private hdriTarget: THREE.WebGLRenderTarget | null = null
  private readonly observer: ResizeObserver | null
  private readonly host: HTMLElement

  constructor(host: HTMLElement, deps: { onQualityEffective?: (tier: EffectiveTier) => void }) {
    this.host = host
    this.camera = new THREE.PerspectiveCamera(58, 1, 0.1, 320)
    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: false })
    this.renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2))
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap
    this.renderer.outputColorSpace = THREE.SRGBColorSpace
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.5
    host.appendChild(this.renderer.domElement)
    // Pack 2 graphics tiers: composer behind direct-render fallback.
    this.renderer.info.autoReset = false // debug overlay accumulates all composer passes per frame
    this.pipeline = new RenderPipeline(this.renderer, this.scene, this.camera, tier => deps.onQualityEffective?.(tier))
    this.resize()
    this.observer = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => this.resize())
      : null
    this.observer?.observe(host)
    // Licensed HDRI as image-based lighting when a valid pack provides one;
    // the shipped empty manifest keeps the procedural sky.
    void loadHdriEnvironment(this.scene, this.renderer).then(target => { this.hdriTarget = target })
  }

  resize(): void {
    this.pipeline.resize(Math.max(1, this.host.clientWidth), Math.max(1, this.host.clientHeight))
  }

  applyTier(quality: ResolvedQuality): void {
    this.pipeline.applyTier(quality)
  }

  render(dt: number): void {
    this.renderer.info.reset()
    this.pipeline.render(dt)
  }

  stats(): { calls: number; triangles: number; geometries: number; textures: number } {
    const info = this.renderer.info
    return {
      calls: info.render.calls,
      triangles: info.render.triangles,
      geometries: info.memory.geometries,
      textures: info.memory.textures,
    }
  }

  dispose(): void {
    this.observer?.disconnect()
    this.renderer.domElement.remove()
    this.pipeline.dispose()
    this.hdriTarget?.dispose()
  }
}
