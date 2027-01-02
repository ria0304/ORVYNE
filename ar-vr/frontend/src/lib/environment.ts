import * as THREE from 'three'

export type Weather = 'clear' | 'cloudy' | 'rain'
export type Season = 'spring' | 'summer' | 'autumn' | 'winter'

export interface EnvironmentOptions {
  season?: Season
  wind?: number
}

export const SEASON_TINT: Record<Season, number> = {
  spring: 0x9ad6a2,
  summer: 0xffe3a3,
  autumn: 0xd99a6c,
  winter: 0xc8dcff,
}

export function seasonTint(season: Season = 'spring'): number {
  return SEASON_TINT[season] ?? SEASON_TINT.spring
}

export function windDrift(wind: number | undefined, dt: number): number {
  const safe = Number.isFinite(wind) ? Math.max(0, Math.min(1, Number(wind))) : 0
  return safe * 12 * Math.max(0, Math.min(0.1, dt))
}

const NIGHT = new THREE.Color(0x050814)
const DAY = new THREE.Color(0x87ceeb)
const OVERCAST = new THREE.Color(0x6b7280)
const RAIN_COUNT = 500
const RAIN_AREA = 80
const RAIN_HEIGHT = 40
/** Length of one falling streak in metres (bottom vertex sits below the top). */
const RAIN_STREAK = 0.7

export interface Environment {
  group: THREE.Group
  /** timeOfDay: 0 = midnight, 0.25 = sunrise, 0.5 = noon, 0.75 = sunset. */
  update(timeOfDay: number, weather: Weather, dt: number, background: THREE.Color, options?: EnvironmentOptions): void
  dispose(): void
}

export function createEnvironment(): Environment {
  const group = new THREE.Group()
  group.name = 'exterior-environment'

  const ambient = new THREE.AmbientLight(0xffffff, 0.4)
  const sun = new THREE.DirectionalLight(0xffffff, 1)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.camera.left = -30
  sun.shadow.camera.right = 30
  sun.shadow.camera.top = 30
  sun.shadow.camera.bottom = -30
  sun.shadow.camera.near = 1
  sun.shadow.camera.far = 120
  const moonLight = new THREE.DirectionalLight(0x8fa8ff, 0)
  group.add(ambient, sun, moonLight)

  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(500, 500),
    new THREE.MeshStandardMaterial({ color: 0x1f2937 }),
  )
  ground.name = 'environment-ground'
  ground.rotation.x = -Math.PI / 2
  ground.position.y = -0.02 // below the home floor to avoid z-fighting
  ground.receiveShadow = true
  group.add(ground)

  const moon = new THREE.Mesh(new THREE.SphereGeometry(2, 16, 16), new THREE.MeshBasicMaterial({ color: 0xf0f0f0 }))
  const moonGlow = new THREE.Mesh(
    new THREE.SphereGeometry(2.6, 16, 16),
    new THREE.MeshBasicMaterial({ color: 0xf0f0f0, opacity: 0.25, transparent: true }),
  )
  moon.add(moonGlow)
  group.add(moon)

  // Two vertices per drop so rain reads as falling streaks, not snow dots.
  const rainPositions = new Float32Array(RAIN_COUNT * 2 * 3)
  for (let i = 0; i < RAIN_COUNT; i++) {
    const x = (Math.random() - 0.5) * RAIN_AREA
    const y = Math.random() * RAIN_HEIGHT
    const z = (Math.random() - 0.5) * RAIN_AREA
    const top = i * 6
    rainPositions[top] = x
    rainPositions[top + 1] = y
    rainPositions[top + 2] = z
    rainPositions[top + 3] = x
    rainPositions[top + 4] = y - RAIN_STREAK
    rainPositions[top + 5] = z
  }
  const rainGeometry = new THREE.BufferGeometry()
  rainGeometry.setAttribute('position', new THREE.BufferAttribute(rainPositions, 3))
  const rain = new THREE.LineSegments(
    rainGeometry,
    new THREE.LineBasicMaterial({ color: 0xa8d4e6, transparent: true, opacity: 0.55 }),
  )
  rain.name = 'rain'
  rain.visible = false
  group.add(rain)

  const seasonalColor = new THREE.Color()

  return {
    group,
    update(t, weather, dt, background, options) {
      const angle = (t - 0.25) * Math.PI * 2
      const elevation = Math.sin(angle)
      // Civil-twilight lift: close to sunrise/sunset the horizon is already
      // glowing, so mornings and evenings should not read as midnight-dark.
      const daylight = Math.min(1, Math.max(0, (elevation + 0.12) * 1.9))
      const dimmer = weather === 'clear' ? 1 : weather === 'cloudy' ? 0.6 : 0.4
      const season = options?.season ?? 'spring'
      seasonalColor.setHex(seasonTint(season))
      const seasonalStrength = season === 'summer' ? 0.05 : season === 'winter' ? 0.08 : 0.11

      sun.position.set(Math.cos(angle) * 60, Math.max(elevation, 0.05) * 60, 20)
      sun.intensity = daylight * 1.55 * dimmer
      sun.color.set(elevation < 0.3 ? 0xffc27a : 0xffffff) // golden hour
      sun.color.lerp(seasonalColor, seasonalStrength)
      moonLight.position.set(-Math.cos(angle) * 60, Math.max(-elevation, 0.05) * 60, -20)
      moonLight.intensity = (1 - daylight) * 0.4
      ambient.intensity = 0.42 + 0.5 * daylight * dimmer
      moon.position.copy(moonLight.position).multiplyScalar(1.5)
      moon.visible = elevation < 0.1

      background.copy(NIGHT).lerp(weather === 'clear' ? DAY : OVERCAST, daylight)
      background.lerp(seasonalColor, seasonalStrength * 0.6)

      rain.visible = weather === 'rain'
      if (rain.visible) {
        const attr = rainGeometry.getAttribute('position') as THREE.BufferAttribute
        const drift = windDrift(options?.wind, dt)
        for (let i = 0; i < RAIN_COUNT; i++) {
          const top = i * 6
          let y = attr.getY(top) - (25 + drift * 2) * dt
          if (y < RAIN_STREAK) y += RAIN_HEIGHT
          let x = attr.getX(top) + drift
          if (x > RAIN_AREA / 2) x -= RAIN_AREA
          if (x < -RAIN_AREA / 2) x += RAIN_AREA
          attr.setY(top, y)
          attr.setY(top + 1, y - RAIN_STREAK)
          attr.setX(top, x)
          attr.setX(top + 1, x)
        }
        attr.needsUpdate = true
      }
    },
    dispose() {
      group.traverse(o => {
        const m = o as THREE.Mesh
        m.geometry?.dispose()
        const material = m.material as THREE.Material | undefined
        material?.dispose()
        const light = o as THREE.Light & { shadow?: { map?: { dispose(): void } } }
        light.shadow?.map?.dispose()
      })
    },
  }
}

export const hourOf = (timeOfDay: number) => timeOfDay * 24

export type LunaExpression = 'idle' | 'happy' | 'thinking' | 'walking' | 'sleepy'
export const LUNA_EXPRESSIONS: LunaExpression[] = ['idle', 'happy', 'thinking', 'walking', 'sleepy']

/** Luna's mood for the hour of the day. */
export function expressionForHour(hour: number): LunaExpression {
  if (hour >= 21 || hour < 6) return 'sleepy'
  if (hour < 12) return 'happy'
  if (hour < 18) return 'thinking'
  return 'idle'
}
