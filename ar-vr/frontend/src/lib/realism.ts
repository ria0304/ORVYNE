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

/* ------------------------------------------------------------------ PBR material helpers */

export interface PBRMaterialParams {
  albedo: THREE.Color
  roughness: number
  metalness: number
  emissive?: THREE.Color
  opacity?: number
}

export function createPBRMaterial(params: PBRMaterialParams): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: params.albedo,
    roughness: params.roughness,
    metalness: params.metalness,
    emissive: params.emissive ?? new THREE.Color(0x000000),
    opacity: params.opacity ?? 1.0,
    transparent: params.opacity && params.opacity < 1,
    side: THREE.DoubleSide,
  })
}

/** Evaluate gold/silver metalness from a string description */
export function metalnessFromMetal(metal: string): number {
  const m = metal.toLowerCase()
  const metalnessMap: Record<string, number> = {
    'yellow gold': 0.85, 'rose gold': 0.88, 'white gold': 0.90,
    'platinum': 0.92, 'sterling silver': 0.82, '14k yellow': 0.86,
  }
  return metalnessMap[m] ?? 0.85
}

/** Evaluate roughness from a string description */
export function roughnessFromMetal(metal: string): number {
  const m = metal.toLowerCase()
  const roughnessMap: Record<string, number> = {
    'yellow gold': 0.65, 'rose gold': 0.72, 'white gold': 0.55,
    'platinum': 0.48, 'sterling silver': 0.78, '14k yellow': 0.68,
  }
  return roughnessMap[m] ?? 0.65
}

/* ------------------------------------------------------------------ atmospheric depth */

export interface FogParameters {
  near: number
  far: number
  color: THREE.Color
}

export function createFogParameters(viewerDistance: number, weather: 'clear' | 'cloudy' | 'rain'): FogParameters {
  const baseFar = Math.max(200, viewerDistance * 3)
  const near = 0.1
  let far = baseFar
  const color = new THREE.Color()
  if (weather === 'rain') {
    color.set(0x5a7aae)
    far = baseFar * 0.6
  } else if (weather === 'cloudy') {
    color.set(0x8992a8)
    far = baseFar * 0.8
  } else {
    color.set(0x87ceeb)
  }
  return { near, far, color }
}

/* ------------------------------------------------------------------ screen-space effects */

export interface SSAOParams {
  kernelRadius: number
  intensity: number
  minDistance: number
  maxDistance: number
}

export interface ScreenSpaceReflectionsParams {
  maxDistance: number
  intensity: number
  roughness: number
}

/* ------------------------------------------------------------------ luna expression timing */

export interface LunaExpressionSchedule {
  [hour: number]: LunaExpression
}

export const DEFAULT_LUNA_SCHEDULE: LunaExpressionSchedule = {
  0: 'sleepy', 1: 'sleepy', 2: 'sleepy', 3: 'sleepy', 4: 'sleepy', 5: 'sleepy',
  6: 'happy', 7: 'happy', 8: 'happy', 9: 'happy', 10: 'happy', 11: 'happy',
  12: 'thinking', 13: 'thinking', 14: 'thinking', 15: 'thinking',
  16: 'idle', 17: 'idle', 18: 'idle', 19: 'idle',
  20: 'happy', 21: 'happy', 22: 'happy', 23: 'sleepy',
}

/** Get Luna expression for current hour of day. */
export function lunaExpressionForTime(timeOfDay: number): LunaExpression {
  const hour = Math.floor((timeOfDay * 24) % 24)
  return DEFAULT_LUNA_SCHEDULE[hour] || 'idle'
}

/* ------------------------------------------------------------------ pure helpers (unit-tested) */

export function approachWetness(current: number, target: number, dt: number): number {
  if (!Number.isFinite(dt) || dt <= 0 || dt > 0.5) return current
  return current + (target - current) * Math.min(1, dt * 3)
}

export function wetnessTarget(weather: 'clear' | 'cloudy' | 'rain'): number {
  if (weather === 'rain') return 1
  if (weather === 'cloudy') return 0.4
  return 0.1
}

/** Surface wetness state shared across realism and surfaces. */
let surfaceWetness = 0.1
export function getSurfaceWetness(): number { return surfaceWetness }
export function setSurfaceWetness(value: number): void { surfaceWetness = Math.max(0, Math.min(1, value)) }

/* ------------------------------------------------------------------ GPU pipeline */

export interface RealisticOptions {
  renderer: THREE.WebGLRenderer
  scene: THREE.Scene
  camera: THREE.PerspectiveCamera
  width: number
  height: number
  /** Lights owned by the environment; the realism layer re-tunes them each frame. */
  sun?: THREE.DirectionalLight | null
  ambient?: THREE.AmbientLight | null
  /** Enable screen-space ambient occlusion */
  ssao?: boolean
  /** Enable screen-space reflections */
  ssr?: boolean
  /** Enable depth of field */
  depthOfField?: boolean
}

/* ------------------------------------------------------------------ GPU pipeline */

export function createRealism(options: RealisticOptions): Realism {
  const { renderer, scene, camera } = options
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 0.9
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap

  // Enhanced sky setup
  const sky = new Sky()
  sky.name = 'orvyne-sky'
  sky.scale.setScalar(900)
  sky.frustumCulled = false
  scene.add(sky)

  // Enhanced environment scene with stronger IBL
  const envScene = new THREE.Scene()
  const envSky = new Sky()
  envSky.scale.setScalar(450)
  envScene.add(envSky)
  const pmrem = new THREE.PMREMGenerator(renderer)
  let envTarget: THREE.WebGLRenderTarget | null = null
  let lastEnvKey = ''

  // Add ground plane with PBR-appropriate material
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(500, 500),
    new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.9, metalness: 0.0 })
  )
  ground.rotation.x = -Math.PI / 2
  ground.position.y = -0.02
  ground.receiveShadow = true
  scene.add(ground)

  // Sun light with PBR-friendly settings
  const sun = new THREE.DirectionalLight(0xffffff, 1.2)
  sun.castShadow = true
  sun.shadow.mapSize.set(2048, 2048)
  const sunShadowCam = sun.shadow.camera
  sunShadowCam.left = -60; sunShadowCam.right = 60; sunShadowCam.top = 60; sunShadowCam.bottom = -60
  sunShadowCam.near = 1; sunShadowCam.far = 300
  sunShadowCam.bias = -0.0005
  sunShadow.normalBias = 0.05
  sunShadow.radius = 3
  scene.add(sun.target)

  // Ambient light with subtle color tweaking
  const ambientLight = new THREE.AmbientLight(0xffffff, 0.35)
  scene.add(ambientLight)

  // Hemisphere light for outdoor PBR consistency
  const hemi = new THREE.HemisphereLight(0xffeebc, 0x4e96c7, 0.4)
  scene.add(hemi)

  const envTargetSize = Math.min(window.devicePixelRatio || 1, 2)
  const target = new THREE.WebGLRenderTarget(options.width * envTargetSize, options.height * envTargetSize, {
    type: THREE.HalfFloatType,
    samples: 4,
  })
  const composer = new EffectComposer(renderer, target)
  composer.setPixelRatio(envTargetSize)
  composer.setSize(options.width, options.height)

  const renderPass = new RenderPass(scene, camera)
  composer.addPass(renderPass)

  // Bloom with realistic parameters
  const bloom = new UnrealBloomPass(
    new THREE.Vector2(options.width, options.height),
    0.4,   // strength
    0.8,   // radius
    0.95   // threshold
  )
  composer.addPass(bloom)

  // SSAO for depth-based ambient occlusion
  if (options.ssao !== false) {
    const ssaoPass = new THREE.PSSAOPass(scene, camera, 512, 512)
    ssaoPass.kernelRadius = 8
    ssaoPass.intensity = 0.5
    ssaoPass.minDistance = 0.001
    ssaoPass.maxDistance = 0.1
    composer.addPass(ssaoPass)
  }

  // Screen-space reflections (optional, performance-intensive)
  if (options.ssr !== false) {
    const ssrPass = new THREE.ShaderPass(
      new THREE.ShaderMaterial({
        uniforms: {
          tDiffuse: { value: null as THREE.Texture | null },
          cameraNear: { value: camera.close },
          cameraFar: { value: camera.far },
          maxDistance: { value: 30 },
          intensity: { value: 0.3 },
        },
        vertexShader: /* glsl */ `
          varying vec2 vUv;
          void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
        fragmentShader: /* glsl */ `
          uniform sampler2D tDiffuse;
          uniform float cameraNear, cameraFar, maxDistance, intensity;
          varying vec2 vUv;
          void main() {
            vec4 color = texture2D(tDiffuse, vUv);
            // Simple screen-space reflection probe fallback
            vec2 uv = vUv;
            float reflection = 0.0;
            for (int i = 0; i < 8; i++) {
              float dx = (float(i) - 3.5) * 0.05;
              float dy = (float(i) - 3.5) * 0.05;
              vec2 sampleUV = uv + vec2(dx, dy);
              reflection += texture2D(tDiffuse, sampleUV).r;
            }
            reflection /= 8.0;
            color.rgb = mix(color.rgb, vec3(reflection), intensity);
            gl_FragColor = color;
          }`,
      })
    )
    composer.addPass(ssrPass)
  }

  // Grade shader for cinematic color grading
  const grade = new ShaderPass(
    new THREE.ShaderMaterial({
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
    })
  )
  composer.addPass(grade)

  const state: SunState = { elevation: 0, daylight: 1, direction: new THREE.Vector3(0, 1, 0), golden: 0 }
  const horizon = new THREE.Color(0x9dbcdc)
  let enabled = true
  let currentPr = envTargetSize
  let elapsed = 0
  let smoothSpeed = 0
  let wet = 0.1
  let sizeW = options.width
  let sizeH = options.height

  const regenerateEnvironment = (weather: 'clear' | 'cloudy' | 'rain', timeOfDay: number) => {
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

      // Surface wetness from weather
      wet = approachWetness(wet, wetnessTarget(u.weather), u.dt)
      setSurfaceWetness(wet)

      // Enhanced grade shader uniforms
      const g = grade.uniforms
      g.uTime.value = elapsed % 10
      g.uSpeed.value = smoothSpeed
      g.uNight.value = 1 - state.daylight
      g.uWarm.value = 0.35 + 0.4 * state.golden + 0.2 * (1 - state.daylight)
      g.uVignette.value = 0.36 + smoothSpeed * 0.2
      bloom.strength = 0.18 + (1 - state.daylight) * 0.5 + wet * 0.12
      bloom.threshold = 0.9 - (1 - state.daylight) * 0.25

      // depth-of-field simulation via focus kernel in grade
      if (g.uFocus === undefined) {
        g.uFocus = { value: camera.position.length() }
      }
      g.uFocus.value = Math.lerp(g.uFocus.value || 0, camera.position.length(), 0.1)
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
      }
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
      if (bloom) bloom.dispose()
      if (ssaoPass) ssaoPass.dispose()
      if (ssrPass) ssrPass.dispose()
      if (grade) grade.dispose()
      bloom?.dispose()
      if (sun) scene.remove(sun.target)
    },
  }
}