import * as THREE from 'three'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js'
import { createPerfGovernor, type PerfGovernor } from '../../lib/realism'
import { GRADE_SHADER, type EffectiveTier, type ResolvedQuality } from './quality'

/**
 * Render pipeline for the Lane (Pack 2, F2.5).
 *
 * Owns the optional EffectComposer (bloom + grade) behind the quality tiers
 * in quality.ts, plus the perf governor from lib/realism: sustained slow
 * frames first step the pixel ratio down, then drop effects entirely, so a
 * weak laptop stays playable instead of stuttering. `low` (and any composer
 * failure) falls back to a plain renderer.render — the game never breaks
 * because a post pass failed to build.
 */
export class RenderPipeline {
  private composer: EffectComposer | null = null
  private gradePass: ShaderPass | null = null
  private governor: PerfGovernor
  private applied: ResolvedQuality | null = null
  private scale = 1
  private elapsed = 0
  private width = 1
  private height = 1
  effectiveTier: EffectiveTier = 'low'

  constructor(
    private renderer: THREE.WebGLRenderer,
    private scene: THREE.Scene,
    private camera: THREE.PerspectiveCamera,
    private onEffectiveChange?: (tier: EffectiveTier) => void,
  ) {
    this.governor = createPerfGovernor()
  }

  /**
   * Apply a resolved tier if it differs from the applied one.
   * Returns the effective tier after applying (governor may force lower).
   */
  private lastResolved: ResolvedQuality | null = null

  applyTier(resolved: ResolvedQuality): EffectiveTier {
    // Called every frame with the same object between settings changes:
    // identity match means "nothing new requested" (governor state stands).
    if (resolved === this.lastResolved) return this.effectiveTier
    this.lastResolved = resolved
    if (this.applied && sameQuality(this.applied, resolved) && this.effectiveTier === resolved.tier) {
      return this.effectiveTier
    }
    // New request (or a re-pick after the governor forced a step-down):
    // fresh governor, full resolution, composer rebuilt for the tier.
    this.governor = createPerfGovernor()
    this.applied = resolved
    this.scale = 1
    this.applyPixelRatio()
    this.rebuildComposer(resolved)
    this.setEffective(this.composer ? resolved.tier : 'low')
    return this.effectiveTier
  }

  /** Render one frame; feed the real frame dt so the governor can step down. */
  render(dt: number): void {
    this.elapsed += dt
    if (this.gradePass) this.gradePass.uniforms.uTime.value = this.elapsed
    const verdict = this.governor.sample(dt)
    if (verdict === 'reduce' && this.scale > 0.45) {
      this.scale = Math.max(0.45, this.scale * 0.75)
      this.applyPixelRatio()
      this.composer?.setPixelRatio(this.currentPixelRatio())
    } else if (verdict === 'disable' && this.effectiveTier !== 'low') {
      this.setEffective('low')
    } else if (verdict === 'restore' && this.applied && this.effectiveTier !== this.applied.tier) {
      // The governor saw a sustained healthy run: climb back to the tier the
      // user asked for instead of staying degraded until reload.
      this.rebuildComposer(this.applied)
      this.setEffective(this.composer ? this.applied.tier : 'low')
    } else if (verdict === 'recover' && this.scale < 1) {
      this.scale = Math.min(1, this.scale / 0.75)
      this.applyPixelRatio()
      this.composer?.setPixelRatio(this.currentPixelRatio())
    }
    if (this.composer && this.effectiveTier !== 'low') {
      this.composer.render()
    } else {
      this.renderer.render(this.scene, this.camera)
    }
  }

  resize(width: number, height: number): void {
    this.width = Math.max(1, width)
    this.height = Math.max(1, height)
    this.renderer.setSize(this.width, this.height, false)
    this.camera.aspect = this.width / this.height
    this.camera.updateProjectionMatrix()
    if (this.composer) {
      this.composer.setPixelRatio(this.currentPixelRatio())
      this.composer.setSize(this.width, this.height)
    }
  }

  dispose(): void {
    this.disposeComposer()
    // Renderer lifecycle is owned by WorldRenderer.
  }

  private setEffective(tier: EffectiveTier): void {
    if (this.effectiveTier === tier) return
    this.effectiveTier = tier
    this.onEffectiveChange?.(tier)
  }

  private currentPixelRatio(): number {
    const cap = this.applied?.pixelRatioCap ?? 1
    const dpr = globalThis.devicePixelRatio || 1
    return Math.max(1, Math.min(cap, dpr) * this.scale)
  }

  private applyPixelRatio(): void {
    this.renderer.setPixelRatio(this.currentPixelRatio())
  }

  private rebuildComposer(resolved: ResolvedQuality): void {
    this.disposeComposer()
    if (!resolved.bloom) return
    const target = new THREE.WebGLRenderTarget(
      this.width * this.currentPixelRatio(),
      this.height * this.currentPixelRatio(),
      { type: THREE.HalfFloatType, samples: 4 },
    )
    try {
      const composer = new EffectComposer(this.renderer, target)
      composer.setPixelRatio(this.currentPixelRatio())
      composer.setSize(this.width, this.height)
      composer.addPass(new RenderPass(this.scene, this.camera))
      composer.addPass(new UnrealBloomPass(
        new THREE.Vector2(this.width, this.height),
        resolved.bloomStrength, 0.55, 0.85,
      ))
      composer.addPass(new OutputPass())
      if (resolved.grade) {
        this.gradePass = new ShaderPass(GRADE_SHADER)
        this.gradePass.uniforms.uGrain.value = resolved.grain
        composer.addPass(this.gradePass)
      }
      this.composer = composer
    } catch (err) {
      // Honest fallback: direct rendering continues; applyTier reports low.
      target.dispose()
      console.warn('[orvyne] post-processing unavailable, rendering direct:', err)
      this.composer = null
    }
  }

  private disposeComposer(): void {
    if (!this.composer) return
    const composer = this.composer as EffectComposer & {
      renderTarget1?: THREE.WebGLRenderTarget
      renderTarget2?: THREE.WebGLRenderTarget
      dispose?: () => void
    }
    try {
      composer.dispose?.()
      composer.renderTarget1?.dispose()
      composer.renderTarget2?.dispose()
    } catch {
      /* best-effort GPU cleanup */
    }
    this.composer = null
    this.gradePass = null
  }
}

function sameQuality(a: ResolvedQuality, b: ResolvedQuality): boolean {
  return a.tier === b.tier && a.pixelRatioCap === b.pixelRatioCap
    && a.bloom === b.bloom && a.grade === b.grade
    && a.bloomStrength === b.bloomStrength && a.grain === b.grain
}
