/**
 * Destination minigame rules (extracted from gameRuntime): arcade marker
 * timing, café order windows and garden growth as pure functions over plain
 * state. GameRuntime keeps the state and delegates here, so the rules are
 * testable without a runtime.
 */

export type GardenPlant = { stage: 'seed' | 'growing' | 'ready' | 'harvested'; progress: number; watered?: boolean }

/** Arcade marker phase (0..1) at a wall-clock instant: a 15 s triangle
 *  wave 0→1→0. Derived from absolute time so the marker keeps sweeping
 *  while the player watches it, instead of advancing 16 ms per press. */
export function arcadePhaseAt(now: number): number {
  const cycleMs = 15000
  const t = ((now % cycleMs) + cycleMs) % cycleMs
  return t < cycleMs / 2 ? t / (cycleMs / 2) : 1 - (t - cycleMs / 2) / (cycleMs / 2)
}

/** The gold zone is the peak window (phase 0.4-0.6). Pressing outside it misses. */
export function arcadeZoneIsHit(now: number): boolean {
  const phase = arcadePhaseAt(now)
  return phase >= 0.4 && phase <= 0.6
}

export const CAFE_STEP_DURATION_MS = 8000

/** Café hit window: the first half of the current step window. */
export function cafeOrderIsHit(step: number, stepStart: number, now: number): boolean {
  if (step <= 0) return false
  const elapsed = now - stepStart
  return elapsed >= 0 && elapsed < CAFE_STEP_DURATION_MS / 2
}

export function cafeStepMessage(step: number, messages: readonly string[]): string {
  if (messages.length === 0) return ''
  const index = Math.max(0, Math.min(step - 1, messages.length - 1))
  return messages[index] ?? ''
}

export const GARDEN_GROW_MS = 4000

/** A plant only grows after being watered: seed→growing→ready, 4 s each. */
export function tickGardenPlants(plants: Map<string, GardenPlant>, now: number): void {
  for (const [plantId, plant] of plants) {
    if (!plant.watered) continue
    if (plant.stage === 'seed' && now - plant.progress > GARDEN_GROW_MS) {
      plants.set(plantId, { ...plant, stage: 'growing', progress: now, watered: false })
    } else if (plant.stage === 'growing' && now - plant.progress > GARDEN_GROW_MS) {
      plants.set(plantId, { ...plant, stage: 'ready', progress: now, watered: false })
    }
  }
}

export function gardenActionIsHit(plants: Map<string, GardenPlant>): boolean {
  for (const plant of plants.values()) {
    if (plant.stage === 'ready') return true
  }
  return false
}

/** One garden interaction: harvest the oldest ready plant if there is one,
 *  otherwise water the most advanced thirsty plant. */
export function gardenAct(plants: Map<string, GardenPlant>, now: number): 'harvested' | 'watered' | 'none' {
  tickGardenPlants(plants, now)
  let harvestId: string | null = null
  let waterId: string | null = null
  let waterStageScore = -1
  for (const [plantId, plant] of plants) {
    if (plant.stage === 'ready' && harvestId === null) harvestId = plantId
    const score = plant.stage === 'growing' ? 1 : plant.stage === 'seed' ? 0 : -1
    if (score >= 0 && !plant.watered && score > waterStageScore) {
      waterId = plantId
      waterStageScore = score
    }
  }
  if (harvestId !== null) {
    const plant = plants.get(harvestId)
    if (plant && plant.stage === 'ready') {
      plants.set(harvestId, { stage: 'seed', progress: now, watered: false })
    }
    return 'harvested'
  }
  if (waterId !== null) {
    const plant = plants.get(waterId)!
    plants.set(waterId, { ...plant, progress: now, watered: true })
    return 'watered'
  }
  return 'none'
}
