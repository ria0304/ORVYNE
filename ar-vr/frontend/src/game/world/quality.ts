/**
 * Graphics quality tiers (Pack 2, F2.5) + daylight exposure (F2.4).
 *
 * Pure definitions only — the actual EffectComposer lives in
 * rendererPipeline.ts and the per-frame perf governor is the already-tested
 * `createPerfGovernor` from lib/realism. Tiers:
 *   low    — direct render, pixel ratio ≤ 1, no bloom/grade (weak laptops)
 *   medium — bloom composer, pixel ratio ≤ 1.5, vignette only via grade off
 *   high   — bloom + grade (vignette/grain), pixel ratio ≤ 2
 *   auto   — resolves to medium; the governor steps down under sustained load
 */

export type QualityTier = 'low' | 'medium' | 'high' | 'auto'
export type EffectiveTier = 'low' | 'medium' | 'high'

export interface ResolvedQuality {
  tier: EffectiveTier
  requested: QualityTier
  /** Cap passed to renderer.setPixelRatio (before governor scaling). */
  pixelRatioCap: number
  bloom: boolean
  bloomStrength: number
  /** Grade pass (vignette + grain). Off in low/medium and under reduced motion. */
  grade: boolean
  grain: number
}

const STORAGE_KEY = 'ory-quality-tier'

export function resolveQuality(
  requested: QualityTier,
  devicePixelRatio: number,
  reducedMotion: boolean,
): ResolvedQuality {
  const tier: EffectiveTier = requested === 'auto' ? 'medium' : requested
  const dpr = Number.isFinite(devicePixelRatio) && devicePixelRatio > 0 ? devicePixelRatio : 1
  if (tier === 'low') {
    return { tier, requested, pixelRatioCap: 1, bloom: false, bloomStrength: 0, grade: false, grain: 0 }
  }
  if (tier === 'medium') {
    return {
      tier, requested,
      pixelRatioCap: Math.min(dpr, 1.5),
      bloom: true, bloomStrength: 0.45,
      grade: false, grain: 0,
    }
  }
  return {
    tier, requested,
    pixelRatioCap: Math.min(dpr, 2),
    bloom: true, bloomStrength: 0.6,
    // Reduced motion: keep bloom, drop grain (photosensitivity-safe).
    grade: true, grain: reducedMotion ? 0 : 0.028,
  }
}

/**
 * Filmic exposure for the direct/composer render paths: lifted at night so
 * lamps/windows carry the scene, pulled up in daylight. Rain dims slightly.
 * F2.4: this replaces WorldCanvas's fixed 1.5 so mornings stop reading dark.
 */
export function exposureForDaylight(daylight: number, isRain: boolean): number {
  const d = Number.isFinite(daylight) ? Math.max(0, Math.min(1, daylight)) : 0.5
  const base = 1.18 + d * 0.42
  return isRain ? base * 0.92 : base
}

/** Persisted tier choice (device-local). Invalid/missing → 'auto'. */
export function loadQualityTier(): QualityTier {
  try {
    const raw = globalThis.localStorage?.getItem(STORAGE_KEY)
    return raw === 'low' || raw === 'medium' || raw === 'high' ? raw : 'auto'
  } catch {
    return 'auto'
  }
}

export function saveQualityTier(tier: QualityTier): void {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, tier)
  } catch {
    /* storage unavailable: the choice applies this session */
  }
}

/** Grade shader (vignette + optional grain), applied after OutputPass. */
export const GRADE_SHADER = {
  name: 'OrvyneGrade',
  uniforms: {
    tDiffuse: { value: null },
    uTime: { value: 0 },
    uVignette: { value: 0.38 },
    uGrain: { value: 0 },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uTime, uVignette, uGrain;
    varying vec2 vUv;
    float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + uTime) * 43758.5453); }
    void main() {
      vec3 col = texture2D(tDiffuse, vUv).rgb;
      vec2 d = vUv - 0.5;
      float vig = smoothstep(0.85, 0.12, sqrt(dot(d, d)));
      col *= mix(1.0 - uVignette, 1.0, vig);
      col += (hash(vUv * 1024.0) - 0.5) * uGrain;
      gl_FragColor = vec4(col, 1.0);
    }`,
}
