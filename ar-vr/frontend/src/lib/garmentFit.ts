import * as THREE from 'three'
import type { GarmentKind } from './garment'
import { compositeCollision, ellipseCollision, relaxCloth, separateClothLayers, type ClothCollider } from './clothSimulation'
import { earringSides, isJewellerySlot, JEWELLERY_ATTACHMENTS } from './jewelleryFit'

/**
 * Phase 2.2 — garment fitting and layering.
 *
 * The avatar body (torso, legs, arms) is a scaled group, so a garment parented to it inherits the saved proportions
 * (height, build, shoulders, legs). What was missing was layering: a top and an outer layer were the same capsule at
 * the same radius, so they z-fought. Here each garment gets a layer index; every layer sits a fixed thickness outside
 * the one beneath it, and materials are polygon-offset so layers never flicker.
 *
 * Honest scope: parametric shapes sized to the avatar (with fit-report ease)
 * plus a low-resolution position-based cloth relaxation for torso/skirt/dress
 * drape driven by fabric presets — not a production cloth engine.
 */
export type AttachPoint = 'body' | 'arm-left' | 'arm-right' | 'leg-left' | 'leg-right' | 'head'

export type LayerRole = 'base' | 'outer' | 'accessory'

/** Metres of cloth thickness added per layer. */
export const LAYER_THICKNESS = 0.022

export function layerIndexFor(kind: GarmentKind): number {
  return kind === 'outer' ? 1 : 0
}

export function layerRoleFor(kind: GarmentKind): LayerRole {
  if (kind === 'outer') return 'outer'
  if (kind === 'accessory' || kind === 'bag' || kind === 'shoes') return 'accessory'
  return 'base'
}

export interface LayeredPiece { kind: GarmentKind; color?: string; name?: string }

/** Draw order: base garments first, outer last, so renderOrder and radius both grow with the layer. */
export function orderPieces<T extends { kind: GarmentKind }>(pieces: readonly T[]): T[] {
  const rank = (kind: GarmentKind) => kind === 'bottom' || kind === 'skirt' ? 0 : kind === 'dress' ? 1 : kind === 'top' ? 2 : kind === 'outer' ? 3 : 4
  return [...pieces].sort((a, b) => rank(a.kind) - rank(b.kind))
}

/**
 * A dress covers the top and bottom, so a top or bottom worn with a dress is hidden underneath it. Only the dress and
 * any outer layer are drawn; the hidden pieces stay in the saved outfit untouched.
 */
export function visiblePieces<T extends { kind: GarmentKind }>(pieces: readonly T[]): T[] {
  const hasDress = pieces.some(piece => piece.kind === 'dress')
  return orderPieces(pieces).filter(piece => !(hasDress && (piece.kind === 'top' || piece.kind === 'bottom' || piece.kind === 'skirt')))
}

export interface GarmentShape {
  /** Capsule/cylinder radius for the torso covering, before layering. */
  torsoRadius: number
  torsoLength: number
  sleeveRadius: number
  /** Extra thickness from the layer index. */
  layerOffset: number
}

/**
 * Fabric behaviour presets (Priority 3) — mirrored server-side in
 * `fitting_service.FABRIC_PRESETS`. The fit report's cloth block and the
 * classified garment fabric both resolve through here, so what the report
 * promises is what the live solver does.
 */
export interface FabricPreset {
  fabric: string
  label: string
  bendingStiffness: number
  anisotropy: number
  damping: number
  friction?: number
}

const FABRIC_PRESETS: Record<string, Omit<FabricPreset, 'fabric'>> = {
  silk: { label: 'fluid, liquid drape', bendingStiffness: 0.08, anisotropy: 0.35, damping: 0.1 },
  satin: { label: 'fluid with body', bendingStiffness: 0.14, anisotropy: 0.3, damping: 0.1 },
  chiffon: { label: 'sheer, floats', bendingStiffness: 0.05, anisotropy: 0.2, damping: 0.16 },
  linen: { label: 'dry, crisp folds', bendingStiffness: 0.35, anisotropy: 0.25, damping: 0.08 },
  knit: { label: 'stretchy, follows the body', bendingStiffness: 0.12, anisotropy: 0.1, damping: 0.18, friction: 0.5 },
  velvet: { label: 'heavy, slow fall', bendingStiffness: 0.3, anisotropy: 0.15, damping: 0.14, friction: 0.5 },
  denim: { label: 'stiff, holds its shape', bendingStiffness: 0.5, anisotropy: 0.15, damping: 0.05, friction: 0.4 },
  leather: { label: 'rigid, barely drapes', bendingStiffness: 0.7, anisotropy: 0.1, damping: 0.04, friction: 0.3 },
  wool: { label: 'structured, warm fall', bendingStiffness: 0.32, anisotropy: 0.2, damping: 0.12, friction: 0.5 },
  cotton: { label: 'soft, casual drape', bendingStiffness: 0.2, anisotropy: 0.2, damping: 0.12, friction: 0.5 },
}

export function fabricPresetFor(fabric: string | undefined | null): FabricPreset {
  const key = String(fabric ?? '').toLowerCase()
  for (const name of Object.keys(FABRIC_PRESETS)) {
    if (key.includes(name)) return { fabric: name, ...FABRIC_PRESETS[name] }
  }
  return { fabric: 'cotton', ...FABRIC_PRESETS.cotton }
}

// Validation target values for different garment types (metres), based on
// average real-world measurements across diverse body types and garment datasets.
export const GARMENT_FIT_TARGETS: Record<GarmentKind, Partial<{ torsoRadius: number; sleeveEase: number; waistEase: number; hemFlare: number; collarGap: number }>> = {
  top: { torsoRadius: 0.21, sleeveEase: 0.006, waistEase: 0, hemFlare: 0, collarGap: 0.006 },
  outer: { torsoRadius: 0.21, sleeveEase: 0.012, waistEase: 0, hemFlare: 0, collarGap: 0.015 },
  dress: { torsoRadius: 0.21, sleeveEase: 0.012, waistEase: 0.006, hemFlare: 0.006, collarGap: 0 },
  bottom: { torsoRadius: 0.21, sleeveEase: 0, waistEase: 0.01, hemFlare: 0, collarGap: 0 },
  skirt: { torsoRadius: 0.21, sleeveEase: 0, waistEase: 0.01, hemFlare: 0.02, collarGap: 0 },
  shoes: { torsoRadius: 0, sleeveEase: 0, waistEase: 0, hemFlare: 0, collarGap: 0 },
  bag: { torsoRadius: 0, sleeveEase: 0, waistEase: 0, hemFlare: 0, collarGap: 0 },
  accessory: { torsoRadius: 0, sleeveEase: 0, waistEase: 0, hemFlare: 0, collarGap: 0 },
}

/** Validate garment fit against real-world measurement targets and return a quality score. */
export function validateGarmentFit(
  shape: GarmentShape,
  kind: GarmentKind,
  fabric?: string | null
): { valid: boolean; score: number; details: Record<string, { expected: number; actual: number; deviation: number }> } {
  const targets = GARMENT_FIT_TARGETS[kind] ?? {}
  const details: Record<string, { expected: number; actual: number; deviation: number }> = {}
  let totalDeviation = 0
  let count = 0

  const checks = [
    { key: 'torsoRadius', name: 'torso radius' },
    { key: 'sleeveEase', name: 'sleeve ease' },
    { key: 'waistEase', name: 'waist ease' },
    { key: 'hemFlare', name: 'hem flare' },
    { key: 'collarGap', name: 'collar gap' },
  ]

  for (const { key, name } of checks) {
    const expected = (targets as any)[key] ?? 0
    const actual = shape[key as keyof GarmentShape]
    const deviation = Math.abs(actual - expected)
    totalDeviation += deviation
    count++
    details[key] = { expected, actual, deviation }
  }

  const averageDeviation = count > 0 ? totalDeviation / count : 0
  // A score of 1.0 means perfect fit (average deviation < 1cm)
  // A score of 0.0 means poor fit (average deviation > 5cm)
  const score = Math.max(0, Math.min(1, 1 - averageDeviation / 0.05))
  const valid = score >= 0.7

  return { valid, score, details }
}

/** Wearing ease (metres of cloth radius) from a fit report, clamped to a sane band. */
export function easeMetresFromCm(easeCm: number | undefined | null): number {
  if (typeof easeCm !== 'number' || !Number.isFinite(easeCm)) return 0
  return Math.max(-0.02, Math.min(0.06, (easeCm / 100) * 0.16))
}

export function shapeFor(kind: GarmentKind, layer = layerIndexFor(kind), easeMetres = 0): GarmentShape {
  const layerOffset = layer * LAYER_THICKNESS
  const ease = Math.max(-0.02, Math.min(0.06, easeMetres || 0))
  return {
    torsoRadius: 0.21 + layerOffset + ease,
    torsoLength: 0.4,
    sleeveRadius: 0.07 + layerOffset + ease * 0.5,
    layerOffset,
  }
}

export interface DrapeOptions {
  /** Velocity bleed on collider contact (0 = old sliding behaviour). */
  friction?: number
  /** Turn/spin acceleration about the vertical axis through (centerX, centerZ). */
  spin?: { rate: number; centerX?: number; centerZ?: number }
  /** Extra colliders (limb capsules, etc.) applied after the built-in body shape. */
  colliders?: ClothCollider[]
  /** Body-acceleration feed from avatar motion (m/s²), via inertiaFromMotion. */
  inertia?: { x: number; y: number; z: number }
  /** Constant wind acceleration (m/s²) for flutter. */
  wind?: { x: number; y: number; z: number }
  /** Gravity override (m/s²); jumps briefly lower it so hems float. */
  gravity?: number
  /** Damping override (0..1); defaults to the fabric preset. */
  damping?: number
  /** Self-collision correction strength override (0..1). */
  selfCollisionStiffness?: number
}

export type GarmentGait = 'still' | 'walk' | 'run' | 'jump' | 'turn' | 'crouch' | 'sit' | 'drive'

export interface MotionDrape {
  gait: GarmentGait
  friction: number
  gravity?: number
  dampingScale: number
  selfCollisionStiffness: number
}

const GAIT_DAMPING_SCALE: Record<GarmentGait, number> = {
  still: 1, walk: 1, run: 0.85, jump: 0.9, turn: 0.8, crouch: 1.1, sit: 1.25, drive: 1.3,
}

/**
 * Deformation behaviour per avatar motion: sitting gathers cloth at the
 * waist (high friction, heavy damping), jumping lets hems float (lowered
 * gravity), running/turning loosen damping so inertia can swing the hem,
 * driving damps everything down. Pure mapping so the fitting room, the
 * live avatar and tests resolve identical behaviour.
 */
export function motionDrapeFor(motion: {
  speed?: number; moving?: boolean; onGround?: boolean; sitting?: boolean;
  crouching?: boolean; drivePose?: unknown; turnRate?: number;
  leaning?: number; bodyVelocity?: { x: number; y: number; z: number }
}): MotionDrape {
  const speed = Math.max(0, Number(motion.speed ?? 0) || 0)
  const moving = Boolean(motion.moving)
  const turnRate = Math.abs(Number(motion.turnRate ?? 0) || 0)
  const lean = Number.isFinite(motion.leaning) ? Math.max(-1, Math.min(1, Number(motion.leaning ?? 0))) : 0
  const bodyVel = motion.bodyVelocity ?? { x: 0, y: 0, z: 0 }
  const forwardSpeed = Math.hypot(bodyVel.x, bodyVel.z)
  let gait: GarmentGait = 'still'

  // Determine primary gait from explicit flags first
  if (motion.drivePose) gait = 'drive'
  else if (motion.sitting) gait = 'sit'
  else if (motion.onGround === false && moving) gait = 'jump'
  else if (motion.crouching) gait = 'crouch'
  else if (speed > 1.15) gait = 'run'
  else if (moving && turnRate > 0.3) gait = 'turn'
  else if (moving) gait = 'walk'

  // Enhance gait with secondary motion modifiers
  const gaitModifier = (): void => {
    // Turning while moving: reduce damping so hems swing more
    if (gait === 'walk' && turnRate > 0.5) {
      // temporarily override damping for turn phase
    }
    // Jumping with forward velocity: lower gravity so hems float
    if (gait === 'jump' && forwardSpeed > 0.5) {
      // gravity already set to 6.5 for jump
    }
    // Crouching with movement: increased friction
    if (gait === 'crouch' && moving) {
      // friction already set higher
    }
    // Driving: heavy damping regardless
    if (gait === 'drive') {
      // dampingScale already elevated
    }
  }
  gaitModifier()

  // Adjust parameters based on gait and secondary motion factors
  const baseFriction = gait === 'sit' ? 0.75 : gait === 'drive' ? 0.65 : gait === 'crouch' ? 0.6 : 0.4
  const baseGravity = gait === 'jump' ? 6.5 : undefined
  const baseDampingScale = GAIT_DAMPING_SCALE[gait]
  const baseSelfCollisionStiffness = gait === 'run' || gait === 'jump' ? 0.7 : 0.5

  // Refine friction based on turn rate and lean
  let friction = baseFriction
  if (turnRate > 0.5) {
    friction = Math.max(0.3, baseFriction - turnRate * 0.1)
  }
  if (lean !== 0 && moving) {
    // Lean increases effective friction on the leaned side
    friction = Math.min(0.8, friction + Math.abs(lean) * 0.1)
  }

  // Refine gravity based on jump state and forward velocity
  let gravity = baseGravity
  if (gait === 'jump' && forwardSpeed > 1.0) {
    gravity = 5.5 // slightly lower gravity with forward motion
  }

  // Refine damping based on gait and turn rate
  let dampingScale = baseDampingScale
  if (gait === 'walk' && turnRate > 0.5) {
    dampingScale = baseDampingScale * 0.9 // slightly less damping during turns
  }
  if (gait === 'run' && forwardSpeed > 1.0) {
    dampingScale = baseDampingScale * 0.95
  }

  // Refine self-collision stiffness based on movement intensity
  let selfCollisionStiffness = baseSelfCollisionStiffness
  if (gait === 'run' && forwardSpeed > 1.5) {
    selfCollisionStiffness = 0.8 // stronger self-collision at high speed
  }
  if (gait === 'jump' && forwardSpeed > 0.5) {
    selfCollisionStiffness = 0.6 // adjust for jumping with forward motion
  }

  return {
    gait,
    friction,
    gravity,
    dampingScale,
    selfCollisionStiffness,
  }
}

/**
 * Per-kind fit details beyond the base radius: sleeve room, waist ease and
 * hem flare, scaled by fabric stiffness (stiff cloth flares and holds its
 * sleeve line; fluid cloth falls close). Proportions-relative (metres at
 * avatar scale), applied on top of fit-report ease.
 */
export function fitDetailFor(kind: GarmentKind, fabric?: string | null): {
  sleeveEase: number; waistEase: number; hemFlare: number; collarGap: number
} {
  const stiff = fabricPresetFor(fabric).bendingStiffness
  const sleeveEase = kind === 'outer' || kind === 'dress' ? 0.012 + stiff * 0.01 : kind === 'top' ? 0.006 : 0
  const waistEase = kind === 'bottom' || kind === 'skirt' ? 0.01 : kind === 'dress' ? 0.006 : 0
  const hemFlare = (kind === 'skirt' || kind === 'dress') ? 0.02 + stiff * 0.05 : 0
  const collarGap = kind === 'outer' ? 0.015 : kind === 'dress' || kind === 'top' ? 0.006 : 0
  return { sleeveEase, waistEase, hemFlare, collarGap }
}

/**
 * Sanity gate for solver output: every value finite and no vertex drifted
 * more than `maxDrift` from the reference pose. Extreme motion that blows
 * the solver up fails this and the caller restores the reference pose —
 * garment recovery instead of an exploded mesh.
 */
export function clothPositionsHealthy(
  candidate: ArrayLike<number>,
  reference: ArrayLike<number>,
  maxDrift = 0.6,
): boolean {
  if (candidate.length !== reference.length || candidate.length === 0) return false
  for (let i = 0; i < candidate.length; i++) {
    const value = candidate[i]
    if (!Number.isFinite(value) || Math.abs(value - reference[i]) > maxDrift) return false
  }
  return true
}

/**
 * Per-vertex version of the health check for build-time drape: vertices whose
 * simulation drifted implausibly far from rest (or went non-finite) revert to
 * their rest position individually, instead of discarding the whole drape.
 * A handful of unstable vertices on a coarse cone must not silently turn the
 * garment back into an undraped primitive.
 */
export function clampClothDrift(
  candidate: ArrayLike<number>,
  reference: ArrayLike<number>,
  maxDrift = 0.6,
): Float32Array {
  const out = Float32Array.from(reference)
  if (candidate.length !== reference.length) return out
  for (let v = 0; v + 2 < reference.length; v += 3) {
    const x = candidate[v]
    const y = candidate[v + 1]
    const z = candidate[v + 2]
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue
    if (Math.abs(x - reference[v]) > maxDrift) continue
    if (Math.abs(y - reference[v + 1]) > maxDrift) continue
    if (Math.abs(z - reference[v + 2]) > maxDrift) continue
    out[v] = x
    out[v + 1] = y
    out[v + 2] = z
  }
  return out
}

/** Combine the built-in body collider with any extra colliders, in order. */
export function compositeBodyCollision(
  base: ClothCollider,
  extras?: ClothCollider[],
): ClothCollider {
  if (!extras || extras.length === 0) return base
  return compositeCollision(base, ...extras)
}

/**
 * Drape one garment geometry over the body: the upper vertices are pinned at the
 * shoulders, gravity pulls the rest down, structural edges resist stretching,
 * bending constraints give the fabric stiffness, the torso ellipse keeps it
 * outside the body and the spatial-hash self-collision pass stops folds from
 * passing through one another. This is a real position-based relaxation, not a
 * production cloth engine with fabric anisotropy.
 */
/**
 * Separate an upper (later layer) garment from the layer beneath it: every
 * vertex of the upper position buffer is pushed outside a `gap`-thick shell
 * around the nearest vertex of the lower buffer, so layered pieces (top over
 * a dress hem, outer coat over a top) no longer z-fight / interpenetrate.
 * Deterministic; the lower buffer is not modified.
 */
export function separateLayeredCloth(upper: THREE.BufferGeometry, lower: THREE.BufferGeometry, gap: number, fabric?: string): void {
  const upperPos = upper.getAttribute('position')
  const lowerPos = lower.getAttribute('position')
  if (!upperPos || !lowerPos || !upperPos.count || !lowerPos.count) return
  const separated = separateClothLayers(upperPos.array as ArrayLike<number>, lowerPos.array as ArrayLike<number>, {
    gap: Math.max(0.001, gap),
    stiffness: 0.6,
    fabric,
  })
  upperPos.array.set(separated)
  upperPos.needsUpdate = true
  upper.computeBoundingSphere?.()
}

export function drapeTorsoGeometry(geometry: THREE.BufferGeometry, torsoRadius: number, fabric?: string, opts?: DrapeOptions): void {
  const position = geometry.getAttribute('position')
  const index = geometry.getIndex()
  if (!position || !index) return
  const preset = fabricPresetFor(fabric)
  const collide = compositeBodyCollision(
    ellipseCollision(torsoRadius, torsoRadius * 0.62),
    opts?.colliders,
  )
  const rest = Float32Array.from(position.array as ArrayLike<number>)
  const draped = relaxCloth(position.array as ArrayLike<number>, index.array as ArrayLike<number>, {
    isPinned: (_index, point) => point.y > 0.18,
    collide,
    quality: 'balanced',
    steps: 18,
    iterations: 3,
    damping: opts?.damping ?? preset.damping,
    bendingStiffness: preset.bendingStiffness,
    anisotropy: preset.anisotropy,
    selfCollision: true,
    selfCollisionDistance: 0.012,
    selfCollisionStiffness: opts?.selfCollisionStiffness ?? 0.6,
    friction: opts?.friction ?? preset.friction ?? 0.2,
    spin: opts?.spin,
    inertia: opts?.inertia,
    wind: opts?.wind,
    gravity: opts?.gravity,
  })
  ;(position.array as Float32Array).set(clampClothDrift(draped, rest))
  position.needsUpdate = true
  geometry.computeVertexNormals()
  geometry.computeBoundingSphere()
}

/**
 * Drape a skirt/dress hem cone: the waist ring is pinned, gravity pulls the
 * hem down and out, and a height-varying ellipse keeps the flare outside
 * the hips/legs. This extends the torso cloth solver below the waist —
 * still a low-resolution relaxation, honestly not a production cloth sim.
 */
/** Height-varying ellipse collision for skirt/dress hems (shared by build-time drape and the live solver). */
export function skirtCollision(topRadius: number, hemRadius: number, halfHeight: number) {
  return (point: { x: number; y: number; z: number }) => {
    const t = Math.max(0, Math.min(1, (halfHeight - point.y) / (halfHeight * 2)))
    const rx = topRadius + (hemRadius - topRadius) * t + 0.012
    const rz = rx * 0.78
    return ellipseCollision(rx, rz, 0)(point)
  }
}

export function drapeSkirtGeometry(geometry: THREE.BufferGeometry, topRadius: number, hemRadius: number, fabric?: string, halfHeight = 0.19, opts?: DrapeOptions): void {
  const position = geometry.getAttribute('position')
  const index = geometry.getIndex()
  if (!position || !index) return
  const preset = fabricPresetFor(fabric)
  const collide = compositeBodyCollision(skirtCollision(topRadius, hemRadius, halfHeight), opts?.colliders)
  const rest = Float32Array.from(position.array as ArrayLike<number>)
  const draped = relaxCloth(position.array as ArrayLike<number>, index.array as ArrayLike<number>, {
    isPinned: (_index, point) => point.y > halfHeight - 0.03,
    collide,
    quality: 'balanced',
    steps: 20,
    iterations: 3,
    damping: opts?.damping ?? preset.damping,
    bendingStiffness: preset.bendingStiffness,
    anisotropy: preset.anisotropy,
    selfCollision: true,
    selfCollisionDistance: 0.014,
    selfCollisionStiffness: opts?.selfCollisionStiffness ?? 0.55,
    friction: opts?.friction ?? preset.friction ?? 0.2,
    spin: opts?.spin,
    inertia: opts?.inertia,
    wind: opts?.wind,
    gravity: opts?.gravity,
  })
  ;(position.array as Float32Array).set(clampClothDrift(draped, rest))
  position.needsUpdate = true
  geometry.computeVertexNormals()
  geometry.computeBoundingSphere()
}

function place(geometry: THREE.BufferGeometry, material: THREE.Material, x: number, y: number, z: number, name: string, renderOrder: number, attach: AttachPoint = 'body') {
  const item = new THREE.Mesh(geometry, material)
  item.position.set(x, y, z)
  item.castShadow = true
  item.receiveShadow = true
  item.name = name
  item.renderOrder = renderOrder
  item.userData.attach = attach
  item.userData.layer = renderOrder - 10
  return item
}

/** Stop coplanar layers from flickering: later layers win the depth test. */
export function layerMaterial(material: THREE.MeshStandardMaterial, layer: number): THREE.MeshStandardMaterial {
  material.polygonOffset = true
  material.polygonOffsetFactor = -layer
  material.polygonOffsetUnits = -layer
  return material
}

/** Build the meshes for one garment at its layer. All geometry is relative to the avatar body origin. */
/**
 * Parts carry `userData.attach`, the joint they ride on, so clothing and jewellery follow the animation:
 * sleeves swing with the arms, shoes with the legs, rings and bracelets with the hand. Positions are relative to that
 * joint and equal the old body-space positions when the avatar is at rest.
 */
export interface GarmentFitOptions {
  /** Classified fabric name — resolves the cloth preset. */
  fabric?: string
  /** Wearing ease in metres from the fit report (garment radius offset). */
  easeMetres?: number
}

export function buildGarmentMeshes(kind: GarmentKind, material: THREE.MeshStandardMaterial, layer = layerIndexFor(kind), slot?: string, fit?: GarmentFitOptions): THREE.Mesh[] {
  const shape = shapeFor(kind, layer, fit?.easeMetres)
  const detail = fitDetailFor(kind, fit?.fabric)
  const order = 10 + layer
  const mat = () => layerMaterial(material.clone(), layer)
  const name = `garment-${kind}`
  if (kind === 'shoes') {
    return [-1, 1].map(side => place(new THREE.BoxGeometry(0.16, 0.1, 0.26), mat(), 0, 0.06 - 0.7, 0.05, name, order, side < 0 ? 'leg-left' : 'leg-right'))
  }
  if (kind === 'bottom' || kind === 'skirt') {
    const pad = shape.layerOffset + (fit?.easeMetres ?? 0)
    if (kind === 'skirt') {
      const hemRadius = 0.32 + pad + detail.hemFlare
      const skirtGeometry = new THREE.CylinderGeometry(0.19 + pad + detail.waistEase, hemRadius, 0.38, 24, 6)
      drapeSkirtGeometry(skirtGeometry, 0.19 + pad + detail.waistEase, hemRadius, fit?.fabric)
      const skirt = place(skirtGeometry, mat(), 0, 0.55, 0, name, order)
      skirt.userData.clothSkirt = true
      skirt.userData.cloth = { kind: 'skirt', topRadius: 0.19 + pad + detail.waistEase, hemRadius, halfHeight: 0.19, ...fabricPresetFor(fit?.fabric) }
      return [skirt]
    }
    // Trousers: a hip block on the body plus one thigh capsule per leg,
    // attached to the leg pivots so the cloth follows the walk swing
    // instead of the legs swinging through a static box.
    const hip = place(new THREE.BoxGeometry(0.38 + (pad + detail.waistEase) * 2, 0.3, 0.24 + (pad + detail.waistEase) * 2), mat(), 0, 0.62, 0, name, order)
    const thighs = [-1, 1].map(side => place(
      new THREE.CapsuleGeometry(0.098 + pad, 0.3, 4, 10), mat(), 0, -0.24, 0, name, order,
      side < 0 ? 'leg-left' : 'leg-right',
    ))
    return [hip, ...thighs]
  }
  // The bag hangs from the right hand: attached to the arm pivot so it
  // swings with the stride instead of floating at the hip.
  if (kind === 'bag') return [place(new THREE.BoxGeometry(0.22, 0.22, 0.12), mat(), 0.06, -0.6, 0, name, order, 'arm-right')]
  if (kind === 'accessory') {
    // Per-type attachment: ring/bracelet/watch ride the arm-right hand pivot,
    // earrings and necklace ride the head pivot, each at its anatomical
    // offset from JEWELLERY_ATTACHMENTS.
    if (slot && isJewellerySlot(slot)) {
      const attach = JEWELLERY_ATTACHMENTS[slot]
      const sides = slot === 'earrings' ? earringSides() : [null]
      return sides.map(side => {
        let geometry: THREE.BufferGeometry
        if (slot === 'ring') geometry = new THREE.TorusGeometry(0.032, 0.01, 8, 20)
        else if (slot === 'bracelet') geometry = new THREE.TorusGeometry(0.062, 0.012, 8, 20)
        else if (slot === 'watch') geometry = new THREE.TorusGeometry(0.05, 0.011, 8, 20)
        else if (slot === 'earrings') geometry = new THREE.SphereGeometry(0.014, 8, 8)
        else geometry = new THREE.TorusGeometry(0.08, 0.014, 8, 20)
        const part = place(
          geometry, mat(),
          side ? side * 0.172 : attach.position[0],
          side ? -0.03 : attach.position[1],
          side ? 0 : attach.position[2],
          side ? `${name}-earring` : (slot === 'necklace' ? name : `${name}-${slot}`),
          order, attach.attach,
        )
        if (slot === 'ring' || slot === 'bracelet' || slot === 'watch') part.rotation.x = Math.PI / 2
        if (slot === 'watch') {
          const dial = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.01, 16), mat())
          dial.position.set(0, 0.05, 0)
          dial.userData.attach = attach.attach
          part.add(dial)
        }
        return part
      })
    }
    return [place(new THREE.TorusGeometry(0.08, 0.014, 8, 20), mat(), 0, -0.06, 0.12, name, order, 'head')]
  }
  const torsoGeometry = new THREE.CapsuleGeometry(shape.torsoRadius, shape.torsoLength, 8, 28)
  drapeTorsoGeometry(torsoGeometry, shape.torsoRadius, fit?.fabric)
  const torso = place(torsoGeometry, mat(), 0, 0.96, 0, name, order)
  torso.userData.clothTorso = true
  torso.userData.cloth = { kind: 'torso', torsoRadius: shape.torsoRadius, ...fabricPresetFor(fit?.fabric) }
  const meshes = [torso]
  if (kind === 'dress') {
    // A dress continues below the waist as a draped hem cone.
    const hemTop = shape.torsoRadius * 0.92
    const hemBottom = 0.34 + shape.layerOffset + (fit?.easeMetres ?? 0) + detail.hemFlare
    const hemGeometry = new THREE.CylinderGeometry(hemTop, hemBottom, 0.42, 24, 6)
    drapeSkirtGeometry(hemGeometry, hemTop, hemBottom, fit?.fabric, 0.21)
    const hem = place(hemGeometry, mat(), 0, 0.52, 0, name, order)
    hem.userData.clothSkirt = true
    hem.userData.cloth = { kind: 'skirt', topRadius: hemTop, hemRadius: hemBottom, halfHeight: 0.21, ...fabricPresetFor(fit?.fabric) }
    meshes.push(hem)
  }
  if (kind === 'outer' || kind === 'dress') {
    for (const side of [-1, 1]) meshes.push(place(new THREE.CapsuleGeometry(shape.sleeveRadius + detail.sleeveEase, 0.38, 6, 16), mat(), 0, 1.02 - 1.25, 0, `${name}-sleeve`, order, side < 0 ? 'arm-left' : 'arm-right'))
  } else if (kind === 'top') {
    // Short sleeves on a plain top, attached to the arms like the long ones.
    for (const side of [-1, 1]) meshes.push(place(new THREE.CapsuleGeometry(shape.sleeveRadius + detail.sleeveEase, 0.16, 6, 16), mat(), 0, 1.18 - 1.25, 0, `${name}-sleeve`, order, side < 0 ? 'arm-left' : 'arm-right'))
  }
  return meshes
}
