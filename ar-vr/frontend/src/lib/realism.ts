import * as THREE from 'three'
import { Sky } from 'three/examples/jsm/objects/Sky.js'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js'
import { SSAOPass } from 'three/examples/jsm/postprocessing/SSAOPass.js'
import type { Weather, LunaExpression } from './environment'
import { approachWetness, getSurfaceWetness, setSurfaceWetness, wetnessTarget } from './surfaces'

/* ------------------------------------------------------------------ pure helpers (unit-tested) */

export interface SunState {
  /** sin of sun elevation: 1 at noon, 0 at the horizon, negative at night. */
  elevation: number
  /** 0 night .. 1 full day, same curve as the rest of the world. */
  daylight: number
  /** Direction from the world towards the sun (unit). */
  direction: THREE.Vector3
  /** 0 = noon white .. 1 = deep golden hour. */
  golden: number
}

export function sunState(timeOfDay: number, out: SunState = { elevation: 0, daylight: 0, direction: new THREE.Vector3(), golden: 0 }): SunState {
  const t = Number.isFinite(timeOfDay) ? timeOfDay : 0.5
  const angle = (t - 0.25) * Math.PI * 2
  const elevation = Math.sin(angle)
  out.elevation = elevation
  out.daylight = Math.min(1, Math.max(0, elevation * 1.5))
  out.direction.set(Math.cos(angle), Math.max(elevation, -0.2), 0.33).normalize()
  const low = 1 - Math.min(1, Math.max(0, elevation / 0.35))
  out.golden = elevation > -0.05 ? low : 0
  return out
}

/** Filmic exposure: bright noon is pulled down a touch, night is lifted so the city lights carry the scene. */
export function exposureFor(daylight: number, weather: Weather): number {
  const base = 0.42 + 0.3 * daylight
  const overcast = weather === 'clear' ? 1 : weather === 'cloudy' ? 0.94 : 0.9
  return base * overcast
}

export interface SkyTuning { turbidity: number; rayleigh: number; mie: number; mieG: number }

export function skyTuning(weather: Weather, golden: number): SkyTuning {
  if (weather === 'rain') return { turbidity: 22, rayleigh: 0.35, mie: 0.04, mieG: 0.7 }
  if (weather === 'cloudy') return { turbidity: 14, rayleigh: 0.9, mie: 0.02, mieG: 0.75 }
  return { turbidity: 3.5 + golden * 6, rayleigh: 1.1 + golden * 1.4, mie: 0.004 + golden * 0.004, mieG: 0.8 }
}

const HORIZON_NIGHT = new THREE.Color(0x070b16)
const HORIZON_DAY = new THREE.Color(0x9dbcdc)
const HORIZON_GOLD = new THREE.Color(0xf3b98a)
const HORIZON_RAIN = new THREE.Color(0x6f7882)

/** Distance-haze colour matching the sky near the horizon, so far buildings dissolve into it. */
export function horizonColor(daylight: number, golden: number, weather: Weather, out: THREE.Color = new THREE.Color()): THREE.Color {
  out.copy(HORIZON_DAY).lerp(HORIZON_GOLD, golden * 0.7)
  if (weather !== 'clear') out.lerp(HORIZON_RAIN, weather === 'rain' ? 0.85 : 0.5)
  return out.lerp(HORIZON_NIGHT, 1 - daylight)
}

export type PerfVerdict = 'ok' | 'reduce' | 'disable' | 'restore' | 'recover'

export interface PerfGovernor { sample(dt: number): PerfVerdict }

/**
 * Watches frame time. A sustained run of slow frames first drops resolution,
 * then switches post-processing off, so software-rendered or low-end GPUs
 * stay playable instead of stuttering.
 *
 * Recovery is hysteretic: after a sustained run of healthy frames the
 * governor walks back up one stage at a time ('restore' re-enables
 * post-processing, 'recover' restores the pixel ratio), so a one-off hitch
 * no longer degrades the session until reload. The recovery window is longer
 * than the degrade window on purpose: dropping quality must be quick, while
 * climbing back is slow enough not to flap between states.
 */
export function createPerfGovernor(slowDt = 1 / 24, window = 90, fastDt = 1 / 55, recoverWindow = 420): PerfGovernor {
  let ema = 1 / 60
  let slow = 0
  let fast = 0
  let stage = 0
  return {
    sample(dt) {
      if (!Number.isFinite(dt) || dt <= 0 || dt > 0.5) return 'ok'
      ema += (dt - ema) * 0.1
      slow = ema > slowDt ? slow + 1 : Math.max(0, slow - 2)
      fast = ema < fastDt ? fast + 1 : Math.max(0, fast - 4)
      if (slow >= window) {
        slow = 0
        fast = 0
        stage = Math.min(2, stage + 1)
        if (stage === 1) return 'reduce'
        if (stage === 2) return 'disable'
      }
      if (stage > 0 && fast >= recoverWindow) {
        fast = 0
        slow = 0
        stage -= 1
        return stage === 1 ? 'restore' : 'recover'
      }
      return 'ok'
    },
  }
}

/* ------------------------------------------------------------------ Luna scheduling */

export const DEFAULT_LUNA_SCHEDULE: Record<number, LunaExpression> = {
  0: 'sleepy', 1: 'sleepy', 2: 'sleepy', 3: 'sleepy', 4: 'sleepy', 5: 'sleepy',
  6: 'happy', 7: 'happy', 8: 'happy', 9: 'happy', 10: 'happy', 11: 'happy',
  12: 'thinking', 13: 'thinking', 14: 'thinking', 15: 'thinking',
  16: 'idle', 17: 'idle', 18: 'idle', 19: 'idle',
  20: 'happy', 21: 'happy', 22: 'happy', 23: 'sleepy',
}

export function lunaExpressionForTime(timeOfDay: number): LunaExpression {
  const hour = Math.floor((timeOfDay * 24) % 24)
  return DEFAULT_LUNA_SCHEDULE[hour] || "idle"
}

/* ------------------------------------------------------------------ GPU pipeline */

const GradeShader = {
  name: 'OrvyneGrade',
  uniforms: {
    tDiffuse: { value: null as THREE.Texture | null },
    uTime: { value: 0 },
    uSpeed: { value: 0 },
    uVignette: { value: 0.42 },
    uGrain: { value: 0.028 },
    uSaturation: { value: 1.08 },
    uContrast: { value: 1.07 },
    uWarm: { value: 0.5 },
    uNight: { value: 0 },
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse;
    uniform float uTime, uSpeed, uVignette, uGrain, uSaturation, uContrast, uWarm, uNight;
    varying vec2 vUv;
    float hash(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233)) + uTime) * 43758.5453); }
    void main() {
      vec2 d = vUv - 0.5;
      float r2 = dot(d, d);
      // Chromatic aberration grows toward the edges and with speed.
      float ca = (0.0006 + uSpeed * 0.0032) * r2 * 4.0;
      vec3 col;
      col.r = texture2D(tDiffuse, vUv + d * ca).r;
      col.g = texture2D(tDiffuse, vUv).g;
      col.b = texture2D(tDiffuse, vUv - d * ca).b;
      // Radial speed blur, cheap four-tap.
      if (uSpeed > 0.02) {
        vec3 acc = col;
        for (int i = 1; i <= 4; i++) {
          acc += texture2D(tDiffuse, vUv - d * (uSpeed * 0.018 * float(i))).rgb;
        }
        col = mix(col, acc / 5.0, smoothstep(0.04, 0.35, r2 * 4.0) * min(1.0, uSpeed * 1.4));
      }
      float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
      // Teal shadows / warm highlights, stronger at night for the neon look.
      vec3 shadowTint = vec3(0.90, 1.00, 1.08);
      vec3 highlightTint = vec3(1.06, 1.00, 0.92);
      col *= mix(shadowTint, highlightTint, smoothstep(0.15, 0.85, luma) * uWarm);
      col = mix(vec3(luma), col, uSaturation + uNight * 0.12);
      col = (col - 0.5) * uContrast + 0.5;
      float vig = smoothstep(0.85, 0.12, sqrt(r2) * (1.0 + uSpeed * 0.35));
      col *= mix(1.0 - uVignette, 1.0, vig);
      col += (hash(vUv * 1024.0) - 0.5) * uGrain;
      gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
    }`,
}

export interface RealismUpdate {
  timeOfDay: number
  weather: Weather
  dt: number
  /** World position the sun shadow follows (usually the player). */
  focus: { x: number; z: number }
  /** Signed vehicle speed in m/s, 0 on foot. Drives blur, aberration and vignette. */
  speed: number
}

export interface Realism {
  update(u: RealismUpdate): void
  render(dt: number): void
  resize(width: number, height: number): void
  /** Colour to use for scene fog so distance haze matches the sky. */
  readonly horizon: THREE.Color
  readonly daylight: number
  dispose(): void
}

export interface RealismOptions {
  renderer: THREE.WebGLRenderer
  scene: THREE.Scene
  camera: THREE.PerspectiveCamera
  width: number
  height: number
  /** Lights owned by the environment; the realism layer re-tunes them each frame. */
  sun?: THREE.DirectionalLight | null
  ambient?: THREE.AmbientLight | null
}

export function createRealism(options: RealismOptions): Realism {
  const { renderer, scene, camera } = options
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 0.9
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap

  const sky = new Sky()
  sky.name = 'orvyne-sky'
  sky.scale.setScalar(900)
  sky.frustumCulled = false
  scene.add(sky)

  // A second sky in its own scene feeds image-based lighting and reflections on glossy paint, glass and wet roads.
  const envScene = new THREE.Scene()
  const envSky = new Sky()
  envSky.scale.setScalar(450)
  envScene.add(envSky)
  const pmrem = new THREE.PMREMGenerator(renderer)
  let envTarget: THREE.WebGLRenderTarget | null = null
  let lastEnvKey = ''

  const sun = options.sun ?? null
  if (sun) {
    sun.shadow.mapSize.set(2048, 2048)
    const cam = sun.shadow.camera
    cam.left = -48; cam.right = 48; cam.top = 48; cam.bottom = -48
    cam.near = 1; cam.far = 260
    cam.updateProjectionMatrix()
    sun.shadow.bias = -0.0004
    sun.shadow.normalBias = 0.05
    sun.shadow.radius = 2.5
    scene.add(sun.target)
  }

  const pr = Math.min(window.devicePixelRatio || 1, 2)
  const target = new THREE.WebGLRenderTarget(options.width * pr, options.height * pr, {
    type: THREE.HalfFloatType,
    samples: 4,
  })
  const composer = new EffectComposer(renderer, target)
  composer.setPixelRatio(pr)
  composer.setSize(options.width, options.height)
  const renderPass = new RenderPass(scene, camera)
  const bloom = new UnrealBloomPass(new THREE.Vector2(options.width, options.height), 0.32, 0.55, 0.92)
  const output = new OutputPass()
  const grade = new ShaderPass(GradeShader)
  composer.addPass(renderPass)
  composer.addPass(bloom)
  const ssaoPass = new SSAOPass(options.width, options.height, camera, scene)
  ssaoPass.kernelSize = 32
  ssaoPass.minDistance = 0.01
  ssaoPass.maxDistance = 1.0
  ssaoPass.onlyAO = true
  composer.addPass(ssaoPass)
  composer.addPass(output)
  composer.addPass(grade)

  const state: SunState = { elevation: 0, daylight: 1, direction: new THREE.Vector3(0, 1, 0), golden: 0 }
  const horizon = new THREE.Color(0x9dbcdc)
  const governor = createPerfGovernor()
  let enabled = true
  let currentPr = pr
  let elapsed = 0
  let smoothSpeed = 0
  let wet = getSurfaceWetness()
  let sizeW = options.width
  let sizeH = options.height

  const regenerateEnvironment = (weather: Weather, timeOfDay: number) => {
    const key = `${weather}:${Math.round(timeOfDay * 100)}`
    if (key === lastEnvKey) return
    lastEnvKey = key
    envTarget?.dispose()
    envTarget = pmrem.fromScene(envScene, 0, 0.1, 1200)
    scene.environment = envTarget.texture
  }

  return {
    horizon,
    get daylight() { return state.daylight },
    update(u) {
      elapsed += u.dt
      sunState(u.timeOfDay, state)
      const tuning = skyTuning(u.weather, state.golden)
      for (const s of [sky, envSky]) {
        const uni = s.material.uniforms
        uni.turbidity.value = tuning.turbidity
        uni.rayleigh.value = tuning.rayleigh
        uni.mieCoefficient.value = tuning.mie
        uni.mieDirectionalG.value = tuning.mieG
        uni.sunPosition.value.copy(state.direction)
      }
      sky.position.copy(camera.position)
      regenerateEnvironment(u.weather, u.timeOfDay)
      scene.environmentIntensity = 0.05 + 0.3 * state.daylight * (u.weather === 'clear' ? 1 : 0.75)

      horizonColor(state.daylight, state.golden, u.weather, horizon)

      renderer.toneMappingExposure = exposureFor(state.daylight, u.weather)

      if (options.ambient) options.ambient.intensity *= 0.3
      if (sun) {
        // Shadows follow the player; snapping the focus to a coarse grid stops edge shimmer while walking.
        const fx = Math.round(u.focus.x / 2) * 2
        const fz = Math.round(u.focus.z / 2) * 2
        const dir = sun.position.clone().normalize()
        if (dir.y < 0.05) dir.y = 0.05
        sun.target.position.set(fx, 0, fz)
        sun.position.set(fx + dir.x * 110, dir.y * 110, fz + dir.z * 110)
        sun.target.updateMatrixWorld()
      }

      wet = approachWetness(wet, wetnessTarget(u.weather), u.dt)
      setSurfaceWetness(wet)

      smoothSpeed += (Math.min(1, Math.abs(u.speed) / 30) - smoothSpeed) * Math.min(1, u.dt * 4)
      const g = grade.uniforms
      g.uTime.value = elapsed % 10
      g.uSpeed.value = smoothSpeed
      g.uNight.value = 1 - state.daylight
      g.uWarm.value = 0.35 + 0.4 * state.golden + 0.2 * (1 - state.daylight)
      g.uVignette.value = 0.36 + smoothSpeed * 0.2
      bloom.strength = 0.18 + (1 - state.daylight) * 0.5 + wet * 0.12
      bloom.threshold = 0.9 - (1 - state.daylight) * 0.25
    },
    render(dt) {
      if (!enabled || renderer.xr.isPresenting) {
        renderer.render(scene, camera)
        return
      }
      const verdict = governor.sample(dt)
      if (verdict === 'reduce' && currentPr > 1) {
        currentPr = 1
        composer.setPixelRatio(1)
        composer.setSize(sizeW, sizeH)
      } else if (verdict === 'disable') {
        enabled = false
        renderer.render(scene, camera)
        return
      } else if (verdict === 'restore') {
        // Post-processing comes back at the reduced pixel ratio first.
        enabled = true
      } else if (verdict === 'recover' && currentPr < pr) {
        currentPr = pr
        composer.setPixelRatio(pr)
        composer.setSize(sizeW, sizeH)
      }
      ssaoPass.camera = camera
      ssaoPass.scene = scene
      composer.render(dt)
    },
    resize(width, height) {
      sizeW = width
      sizeH = height
      composer.setPixelRatio(currentPr)
      composer.setSize(width, height)
    },
    dispose() {
      envTarget?.dispose()
      pmrem.dispose()
      scene.environment = null
      scene.remove(sky)
      sky.geometry.dispose()
      sky.material.dispose()
      envSky.geometry.dispose()
      envSky.material.dispose()
      composer.dispose()
      target.dispose()
      bloom.dispose()
      if (sun) scene.remove(sun.target)
    },
  }
}
