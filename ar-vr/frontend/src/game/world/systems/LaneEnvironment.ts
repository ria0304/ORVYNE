/**
 * Lane environment system (extracted from WorldCanvas): day/night sky,
 * weather-driven road state, seasonal foliage + weekly trend tints, festival
 * bunting and storm flashes. One `update()` per frame returns the lane clock.
 */
import * as THREE from 'three'
import { createEnvironment, type Environment } from '../../../lib/environment'
import { clockState, daylightFor, type LaneClockState } from '../laneClock'
import { trendForDay } from '../trend'
import { finaleWindow } from '../laneNpcs'
import { exposureForDaylight } from '../quality'
import type { WorldLayout } from '../scene'

const DRY_ROAD = new THREE.Color(0x323947)
const WET_ROAD = new THREE.Color(0x222938)
const SNOW_ROAD = new THREE.Color(0x8f9aa6)
const LEAF_TINTS: Record<string, number[]> = {
  spring: [0x4c7a5c, 0x5d8a6a, 0x43755a],
  summer: [0x3e6b55, 0x4c7a5c, 0x35604a],
  autumn: [0xc26a2e, 0xd9822b, 0xa85a28],
  winter: [0x8a9a8a, 0x96a894, 0x7d8f7d],
}

export const TITLE_ELAPSED = 103 // ~18:40 dusk on day 0 under laneClock's mapping

export class LaneEnvironment {
  readonly env: Environment
  private lastTrendWeek = -1
  private lastLeafSeason = ''
  private nextFlashAt = 20
  private flashUntil = -1

  constructor(scene: THREE.Scene) {
    this.env = createEnvironment()
    scene.add(this.env.group)
  }

  update(
    dt: number,
    elapsed: number,
    mode: string,
    layout: WorldLayout,
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
  ): LaneClockState {
    const clock = mode === 'title' ? clockState(TITLE_ELAPSED) : clockState(elapsed)
    if (scene.background instanceof THREE.Color) {
      this.env.update(clock.timeOfDay, clock.weather, dt, scene.background, {
        season: clock.season, wind: clock.wind,
      })
      if (scene.fog instanceof THREE.Fog) scene.fog.color.copy(scene.background)
    }
    layout.litWindowMaterial.emissiveIntensity = 0.12 + (1 - daylightFor(clock.timeOfDay)) * 1.35
    // Exposure follows daylight; rain wets the road, raises puddles, tightens fog.
    const daylight = daylightFor(clock.timeOfDay)
    const isRain = clock.weather === 'rain'
    const exposureTarget = exposureForDaylight(daylight, isRain)
    renderer.toneMappingExposure += (exposureTarget - renderer.toneMappingExposure) * Math.min(1, dt * 2)
    const wetK = Math.min(1, dt * 1.5)
    layout.roadMaterial.roughness += ((isRain ? 0.35 : 0.95) - layout.roadMaterial.roughness) * wetK
    layout.roadMaterial.metalness += ((isRain ? 0.12 : 0) - layout.roadMaterial.metalness) * wetK
    layout.roadMaterial.color.lerp(isRain ? WET_ROAD : clock.season === 'winter' ? SNOW_ROAD : DRY_ROAD, wetK)
    if (clock.season !== this.lastLeafSeason) {
      this.lastLeafSeason = clock.season
      const tints = LEAF_TINTS[clock.season]
      layout.leafMaterials.forEach((material, index) => material.color.setHex(tints[index % tints.length]))
    }
    const trendWeek = Math.floor(clock.dayIndex / 7)
    if (trendWeek !== this.lastTrendWeek) {
      this.lastTrendWeek = trendWeek
      const trend = trendForDay(clock.dayIndex)
      layout.displayMaterials.forEach((material, index) => {
        const tint = new THREE.Color(trend.accent)
        tint.offsetHSL(0, 0, (index - 1) * 0.07)
        material.color.copy(tint)
      })
    }
    layout.puddleMaterial.opacity += ((isRain ? 0.85 : 0) - layout.puddleMaterial.opacity) * wetK
    const isDawnFog = clock.hour >= 5.5 && clock.hour < 8.5 && !isRain
    if (scene.fog instanceof THREE.Fog) {
      scene.fog.near += ((isRain ? 20 : isDawnFog ? 12 : 36) - scene.fog.near) * wetK
      scene.fog.far += ((isRain ? 62 : isDawnFog ? 52 : 95) - scene.fog.far) * wetK
    }
    // Festival bunting on festival days; photosensitivity-safe soft storm flash.
    layout.festival.visible = clock.dayIndex % 14 === 6 || finaleWindow(clock.dayIndex)
    layout.gardenFireflies.visible = clock.isNight
    if (isRain && elapsed > this.nextFlashAt) {
      this.nextFlashAt = elapsed + 14 + Math.random() * 14
      this.flashUntil = elapsed + 0.12
    }
    if (layout.houseLights.hemi) {
      const baseHemi = layout.houseLights.hemi.intensity
      layout.houseLights.hemi.intensity = elapsed < this.flashUntil ? baseHemi + 0.22 : baseHemi
    }
    return clock
  }

  dispose(): void {
    this.env.dispose()
  }
}
