import * as THREE from 'three'
import type { LunaExpression } from './environment'
import type { PlayerState } from './player'
import type { WallCollider } from './collision'
import { followTarget, planLunaPath, stepLunaFollow, LUNA_RADIUS, type LunaFollowResult } from './lunaFollow'
import { isPlanSegmentClear } from './navGrid'

export interface LunaState {
  isFollowing: boolean
  currentExpression: LunaExpression
  voiceVolume: number
  voiceMuted: boolean
  battery: number
  zone: string
  interactionStatus: 'none' | 'providing_help' | 'idle'
  speechActive: boolean
  speechText: string
}

/** Cosmetic identity of one user's Luna. Persisted by the gateway. */
export type LunaAccessory = 'none' | 'antenna' | 'visor' | 'halo'
export type LunaTheme = 'companion' | 'aurora' | 'ember' | 'mint' | 'midnight'

export interface LunaAppearance {
  shellColor: string
  eyeColor: string
  accentColor: string
  accessory: LunaAccessory
}

/** A saved appearance plus the identity fields shown in the companion panel. */
export interface LunaProfile extends LunaAppearance {
  name: string
  theme: LunaTheme
}

export const LUNA_ACCESSORIES: LunaAccessory[] = ['none', 'antenna', 'visor', 'halo']

export const LUNA_THEME_PRESETS: Record<LunaTheme, { label: string; shellColor: string; eyeColor: string; accentColor: string }> = {
  companion: { label: 'Companion', shellColor: '#4a3d67', eyeColor: '#00ffcc', accentColor: '#5d5185' },
  aurora: { label: 'Aurora', shellColor: '#2f4858', eyeColor: '#7dd3fc', accentColor: '#33658a' },
  ember: { label: 'Ember', shellColor: '#5c2f2f', eyeColor: '#fbbf24', accentColor: '#8a4b2f' },
  mint: { label: 'Mint', shellColor: '#2f5c4a', eyeColor: '#a7f3d0', accentColor: '#3f7a61' },
  midnight: { label: 'Midnight', shellColor: '#232338', eyeColor: '#c4b5fd', accentColor: '#3b3b5c' },
}

export const LUNA_DEFAULT_APPEARANCE: LunaAppearance = {
  shellColor: '#4a3d67',
  eyeColor: '#00ffcc',
  accentColor: '#5d5185',
  accessory: 'none',
}

export const LUNA_DEFAULT_PROFILE: LunaProfile = {
  name: 'Luna',
  theme: 'companion',
  ...LUNA_DEFAULT_APPEARANCE,
}

const HEX_COLOR = /^#[0-9a-fA-F]{6}$/

const validColor = (value: unknown): string | null => (typeof value === 'string' && HEX_COLOR.test(value.trim()) ? value.trim().toLowerCase() : null)

const validAccessory = (value: unknown): LunaAccessory | null =>
  (typeof value === 'string' && (LUNA_ACCESSORIES as string[]).includes(value) ? value as LunaAccessory : null)

const validTheme = (value: unknown): LunaTheme | null =>
  (typeof value === 'string' && value in LUNA_THEME_PRESETS ? value as LunaTheme : null)

/** Merge a partial patch into a complete palette; invalid fields keep their current value. */
function mergeLunaAppearance(current: LunaAppearance, patch?: Partial<LunaAppearance> | null): LunaAppearance {
  if (!patch) return current
  return {
    shellColor: validColor(patch.shellColor) ?? current.shellColor,
    eyeColor: validColor(patch.eyeColor) ?? current.eyeColor,
    accentColor: validColor(patch.accentColor) ?? current.accentColor,
    accessory: validAccessory(patch.accessory) ?? current.accessory,
  }
}

/** Accept partial/remote input but always return a complete, valid palette. */
export function normalizeLunaAppearance(appearance?: Partial<LunaAppearance> | null): LunaAppearance {
  const pick = (value: unknown, fallback: string) => validColor(value) ?? fallback
  return {
    shellColor: pick(appearance?.shellColor, LUNA_DEFAULT_APPEARANCE.shellColor),
    eyeColor: pick(appearance?.eyeColor, LUNA_DEFAULT_APPEARANCE.eyeColor),
    accentColor: pick(appearance?.accentColor, LUNA_DEFAULT_APPEARANCE.accentColor),
    accessory: validAccessory(appearance?.accessory) ?? LUNA_DEFAULT_APPEARANCE.accessory,
  }
}

/** Normalise a full profile coming from the gateway or local storage. */
export function normalizeLunaProfile(profile?: Partial<LunaProfile> | null): LunaProfile {
  const appearance = normalizeLunaAppearance(profile)
  return {
    ...appearance,
    name: typeof profile?.name === 'string' && profile.name.trim() ? profile.name.trim().slice(0, 40) : LUNA_DEFAULT_PROFILE.name,
    theme: validTheme(profile?.theme) ?? LUNA_DEFAULT_PROFILE.theme,
  }
}

const COLORS: Record<LunaExpression, number> = {
  idle: 0x00ffcc,
  happy: 0xffd166,
  thinking: 0x74b9ff,
  walking: 0x55efc4,
  sleepy: 0x6c5ce7,
}

/** Visual scale of Luna's model (the raw model is about 1.2 m tall) and her hover height above the ground she follows over. */
export const LUNA_SCALE = 0.45
export const LUNA_HOVER = 0.5

const shortestAngle = (angle: number) => Math.atan2(Math.sin(angle), Math.cos(angle))

/**
 * Word-wrap Luna's speech for the in-world bubble. Pure so it can be tested
 * without a canvas; keeps at most `maxLines` lines and marks truncation.
 */
export function wrapSpeechText(text: string, maxCharsPerLine = 34, maxLines = 3): string[] {
  const words = text.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return []
  const all: string[] = []
  let line = ''
  for (const word of words) {
    const candidate = line ? `${line} ${word}` : word
    if (candidate.length <= maxCharsPerLine || !line) line = candidate
    else {
      all.push(line)
      line = word
    }
  }
  if (line) all.push(line)
  if (all.length <= maxLines) return all
  const kept = all.slice(0, maxLines)
  const last = kept[maxLines - 1]
  kept[maxLines - 1] = `${last.slice(0, Math.max(0, maxCharsPerLine - 1))}…`
  return kept
}

export function createLuna(initialAppearance?: Partial<LunaAppearance> | null) {
  let appearance = normalizeLunaAppearance(initialAppearance)

  const material = new THREE.MeshStandardMaterial({
    color: appearance.shellColor,
    roughness: 0.8,
    metalness: 0.1,
    emissive: appearance.shellColor,
    emissiveIntensity: 0.3,
  })

  const jointMaterial = new THREE.MeshStandardMaterial({
    color: appearance.accentColor,
    roughness: 0.4,
    metalness: 0.5,
    emissive: appearance.accentColor,
    emissiveIntensity: 0.2,
  })

  const eyeMaterial = new THREE.MeshStandardMaterial({
    color: appearance.eyeColor,
    emissive: appearance.eyeColor,
    emissiveIntensity: 0.8,
    transparent: true,
    opacity: 0.9,
  })

  const reflectorMaterial = new THREE.MeshBasicMaterial({
    color: 0xf0f0ff,
    transparent: true,
    opacity: 0.4,
  })

  const headOuter = new THREE.Mesh(new THREE.SphereGeometry(0.20, 24, 24), material)
  headOuter.position.set(0, 1.0, 0)

  const leftEye = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 12), eyeMaterial)
  leftEye.position.set(-0.06, 1.1, 0.14)
  const leftEyeReflector = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 12), reflectorMaterial)
  leftEyeReflector.position.set(-0.06, 1.1, 0.20)

  const rightEye = new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 12), eyeMaterial)
  rightEye.position.set(0.06, 1.1, 0.14)
  const rightEyeReflector = new THREE.Mesh(new THREE.SphereGeometry(0.11, 12, 12), reflectorMaterial)
  rightEyeReflector.position.set(0.06, 1.1, 0.20)

  const headRing = new THREE.Mesh(new THREE.TorusGeometry(0.18, 0.03, 8, 16), jointMaterial)
  headRing.position.set(0, 1.0, 0)

  const chest = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.22, 0.6, 12), material)
  chest.position.set(0, 0.42, 0)

  const chettpod = new THREE.Mesh(new THREE.SphereGeometry(0.09, 12, 12), material)
  chettpod.position.set(0, 0.35, 0.08)

  const leftArm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.2, 4, 12), jointMaterial)
  leftArm.position.set(-0.35, 0.75, 0)
  const rightArm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.2, 4, 12), jointMaterial)
  rightArm.position.set(0.35, 0.75, 0)

  const leftLeg = new THREE.Mesh(new THREE.CapsuleGeometry(0.06, 0.3, 4, 12), jointMaterial)
  leftLeg.position.set(-0.10, 0.15, 0)
  const rightLeg = new THREE.Mesh(new THREE.CapsuleGeometry(0.06, 0.3, 4, 12), jointMaterial)
  rightLeg.position.set(0.10, 0.15, 0)

  const leftFoot = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 12), jointMaterial)
  leftFoot.position.set(-0.10, 0, 0.02)
  const rightFoot = new THREE.Mesh(new THREE.SphereGeometry(0.08, 12, 12), jointMaterial)
  rightFoot.position.set(0.10, 0, 0.02)

  // Optional cosmetic accessories, toggled by the saved profile.
  const antenna = new THREE.Group()
  const antennaStem = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.16, 6), jointMaterial)
  antennaStem.position.y = 1.28
  const antennaTip = new THREE.Mesh(new THREE.SphereGeometry(0.035, 10, 10), eyeMaterial)
  antennaTip.position.y = 1.38
  antenna.add(antennaStem, antennaTip)
  const visor = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.018, 8, 24, Math.PI), jointMaterial)
  visor.position.set(0, 1.12, 0.12)
  const halo = new THREE.Mesh(new THREE.TorusGeometry(0.16, 0.012, 8, 24), eyeMaterial)
  halo.rotation.x = Math.PI / 2
  halo.position.y = 1.36

  const mesh = new THREE.Group()
  mesh.name = 'luna'
  mesh.position.y = LUNA_HOVER
  // Luna is a tiny companion robot: about half a metre tall, hovering near the player's waist.
  mesh.scale.setScalar(LUNA_SCALE)
  mesh.add(
    headOuter, leftEye, leftEyeReflector, rightEye, rightEyeReflector, headRing,
    chest, chettpod, leftArm, rightArm, leftLeg, rightLeg, leftFoot, rightFoot,
    antenna, visor, halo,
  )

  // In-world speech bubble. Browser only: unit tests run without a DOM.
  let bubble: THREE.Sprite | null = null
  let bubbleContext: CanvasRenderingContext2D | null = null
  let bubbleTexture: THREE.CanvasTexture | null = null
  if (typeof document !== 'undefined') {
    const canvas = document.createElement('canvas')
    canvas.width = 512
    canvas.height = 160
    bubbleContext = canvas.getContext('2d')
    bubbleTexture = new THREE.CanvasTexture(canvas)
    bubble = new THREE.Sprite(new THREE.SpriteMaterial({ map: bubbleTexture, transparent: true, depthWrite: false }))
    bubble.scale.set(2.3, 0.72, 1)
    bubble.position.set(0, 1.72, 0)
    bubble.visible = false
    mesh.add(bubble)
  }

  let eyeBlinkTimer = 0
  let reactionTimer = -1
  let reactionBaseY = LUNA_HOVER
  let hoverBaseY = LUNA_HOVER
  let batteryLevel = 100
  const batteryDecayRate = 0.0005
  let currentExpression: LunaExpression | null = null
  let stuckSeconds = 0
  let summoned = false
  const followTargetPoint = { x: 0, z: 0 }
  /** Cached route around walls while the direct line is blocked. */
  let navPath: { x: number; z: number }[] | null = null
  let navCooldown = 0

  function applyAccessory() {
    antenna.visible = appearance.accessory === 'antenna'
    visor.visible = appearance.accessory === 'visor'
    halo.visible = appearance.accessory === 'halo'
  }

  function drawSpeechBubble(text: string) {
    if (!bubbleContext || !bubbleTexture) return
    const ctx = bubbleContext
    const w = 512
    const h = 160
    ctx.clearRect(0, 0, w, h)
    const lines = wrapSpeechText(text)
    if (!lines.length) return
    const boxH = 26 + lines.length * 28
    const x = 10
    const y = h - boxH - 16
    const bw = w - 20
    const r = 18
    ctx.beginPath()
    ctx.moveTo(x + r, y)
    ctx.lineTo(x + bw - r, y)
    ctx.quadraticCurveTo(x + bw, y, x + bw, y + r)
    ctx.lineTo(x + bw, y + boxH - r)
    ctx.quadraticCurveTo(x + bw, y + boxH, x + bw - r, y + boxH)
    ctx.lineTo(x + r, y + boxH)
    ctx.quadraticCurveTo(x, y + boxH, x, y + boxH - r)
    ctx.lineTo(x, y + r)
    ctx.quadraticCurveTo(x, y, x + r, y)
    ctx.closePath()
    ctx.fillStyle = 'rgba(10, 12, 20, 0.92)'
    ctx.fill()
    ctx.lineWidth = 4
    ctx.strokeStyle = appearance.accentColor
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(w / 2 - 12, y + boxH)
    ctx.lineTo(w / 2, y + boxH + 14)
    ctx.lineTo(w / 2 + 12, y + boxH)
    ctx.closePath()
    ctx.fillStyle = 'rgba(10, 12, 20, 0.92)'
    ctx.fill()
    ctx.fillStyle = '#f4f1e8'
    ctx.font = '600 24px Inter, system-ui, sans-serif'
    ctx.textAlign = 'left'
    ctx.textBaseline = 'top'
    lines.forEach((line, i) => ctx.fillText(line, 26, y + 12 + i * 28))
    bubbleTexture.needsUpdate = true
  }

  function setSpeech(active: boolean, text: string) {
    if (!bubble) return
    const visible = active && !!text.trim()
    bubble.visible = visible
    if (visible) drawSpeechBubble(text)
  }

  function applyEyeColor() {
    const hex = currentExpression && currentExpression !== 'idle' ? COLORS[currentExpression] : appearance.eyeColor
    eyeMaterial.color.set(hex)
    eyeMaterial.emissive.set(hex)
  }

  function doBlink(dt: number) {
    eyeBlinkTimer += dt
    if (eyeBlinkTimer < 10) return
    eyeBlinkTimer = 0
    leftEye.scale.setScalar(0.1)
    rightEye.scale.setScalar(0.1)
    setTimeout(() => {
      leftEye.scale.setScalar(1)
      rightEye.scale.setScalar(1)
    }, 100)
  }

  function animateIdle(dt: number, time: number) {
    doBlink(dt)
    mesh.rotation.y += Math.sin(time * 0.5) * 0.001
    mesh.position.y = hoverBaseY + Math.sin(time * 0.8) * 0.02
    leftArm.rotation.z = Math.sin(time * 0.3) * 0.1
    rightArm.rotation.z = Math.cos(time * 0.3) * 0.1
    chest.scale.x = 0.98 + Math.sin(time * 0.6) * 0.02
    chest.scale.y = 0.98 + Math.sin(time * 0.6 + Math.PI * 0.5) * 0.02
    leftLeg.rotation.x = Math.sin(time * 0.2) * 0.02
    rightLeg.rotation.x = Math.cos(time * 0.2) * 0.02
  }

  function animateWalking(dt: number, speed: number, time: number) {
    const legSwing = 0.5 + speed * 2
    const armSwing = 0.8 + speed * 1.5
    const phase = time * 2
    leftLeg.rotation.x = Math.sin(phase + Math.PI) * legSwing * 0.6
    rightLeg.rotation.x = Math.sin(phase) * legSwing * 0.6
    leftArm.rotation.z = Math.sin(phase + Math.PI) * armSwing * 0.4
    rightArm.rotation.z = Math.sin(phase) * armSwing * 0.4
    mesh.position.y = hoverBaseY + Math.abs(Math.sin(phase * 1.5)) * 0.03
  }

  function animateTurn(dt: number, currentYaw: number, targetYaw: number, time: number) {
    let angleDiff = targetYaw - currentYaw
    while (angleDiff > Math.PI) angleDiff -= 2 * Math.PI
    while (angleDiff < -Math.PI) angleDiff += 2 * Math.PI
    const maxSpeed = 0.3
    const targetSpeed = Math.sign(angleDiff) * Math.min(Math.abs(angleDiff), maxSpeed)
    mesh.rotation.y += targetSpeed * dt
    const turnFactor = 0.5 + 0.5 * Math.abs(targetSpeed / maxSpeed)
    leftArm.rotation.z = Math.cos(time * 3) * 0.15 * turnFactor
    rightArm.rotation.z = -Math.cos(time * 3) * 0.15 * turnFactor
  }

  function doReaction() {
    reactionTimer = 0
    reactionBaseY = mesh.position.y
  }

  function animateReaction(dt: number) {
    if (reactionTimer < 0) return
    reactionTimer += dt
    if (reactionTimer < 0.2) mesh.position.y = reactionBaseY + 0.01 * Math.sin(reactionTimer * 40)
    else if (reactionTimer < 0.3) mesh.position.y = reactionBaseY + (reactionTimer - 0.2) * 0.2
    else {
      mesh.position.y = reactionBaseY
      reactionTimer = -1
    }
  }

  /**
   * Companion movement: steer toward the owner around walls and furniture,
   * recover when lost or blocked, and face travel (or the owner when still).
   * Independent of the AI provider.
   */
  function follow(player: PlayerState, dt: number, time: number, colliders: readonly WallCollider[] = []): LunaFollowResult {
    followTarget({ x: player.position.x, z: player.position.z, yaw: player.yaw }, followTargetPoint)
    const previousX = mesh.position.x
    const previousZ = mesh.position.z
    // Route around walls: when the direct line is blocked, plan a grid path
    // and refresh it on a short cooldown as the owner moves. Clear it as soon
    // as the straight line opens so Luna stops obeying stale waypoints.
    navCooldown = Math.max(0, navCooldown - dt)
    if (!colliders.length) {
      navPath = null
    } else {
      const straightClear = isPlanSegmentClear(
        { x: previousX, z: previousZ }, followTargetPoint, colliders, LUNA_RADIUS + 0.05,
      )
      if (straightClear) navPath = null
      else if (!navPath || navCooldown <= 0) {
        navPath = planLunaPath({ x: previousX, z: previousZ }, followTargetPoint, colliders)
        navCooldown = 0.5
      }
    }
    const result = stepLunaFollow({
      position: { x: previousX, z: previousZ },
      target: followTargetPoint,
      colliders,
      dt,
      y: player.position.y,
      stuckSeconds,
      summoned,
      path: navPath ?? undefined,
    })
    stuckSeconds = result.stuckSeconds
    if (result.recovered) navPath = null
    else if (navPath && result.pathConsumed > 0) {
      const remaining = navPath.slice(result.pathConsumed)
      navPath = remaining.length ? remaining : null
    }
    mesh.position.x = result.position.x
    mesh.position.z = result.position.z
    hoverBaseY = player.position.y + LUNA_HOVER
    mesh.position.y += (hoverBaseY - mesh.position.y) * Math.min(1, 8 * dt)

    const movedX = mesh.position.x - previousX
    const movedZ = mesh.position.z - previousZ
    const desiredYaw = Math.hypot(movedX, movedZ) > 1e-3
      ? Math.atan2(movedX, movedZ)
      : Math.atan2(player.position.x - mesh.position.x, player.position.z - mesh.position.z)
    mesh.rotation.y += shortestAngle(desiredYaw - mesh.rotation.y) * Math.min(1, 6 * dt)

    if (summoned && result.arrived) summoned = false
    return result
  }

  function summon() {
    summoned = true
    stuckSeconds = 0
  }

  function setExpression(expression: LunaExpression) {
    if (currentExpression === expression) return
    currentExpression = expression
    applyEyeColor()
  }

  function setAppearance(next: Partial<LunaAppearance> | null | undefined) {
    appearance = mergeLunaAppearance(appearance, next)
    material.color.set(appearance.shellColor)
    material.emissive.set(appearance.shellColor)
    jointMaterial.color.set(appearance.accentColor)
    jointMaterial.emissive.set(appearance.accentColor)
    applyAccessory()
    applyEyeColor()
  }

  applyAccessory()

  return {
    mesh,
    setExpression,
    setAppearance,
    setSpeech,
    getAppearance(): LunaAppearance { return { ...appearance } },
    follow,
    summon,
    isSummoned() { return summoned },
    animateWalking,
    animateTurn,
    animateIdle,
    animateReaction,
    doReaction,
    getBattery() { return batteryLevel },
    setBattery(value: number) { batteryLevel = Math.max(0, Math.min(100, value)) },
    getBatteryDecayRate() { return batteryDecayRate },
    dispose() {
      const geometries = new Set<THREE.BufferGeometry>()
      const materials = new Set<THREE.Material | THREE.Material[]>()
      mesh.traverse(child => {
        if (!(child instanceof THREE.Mesh)) return
        geometries.add(child.geometry)
        const childMaterial = child.material
        if (Array.isArray(childMaterial)) childMaterial.forEach(m => materials.add(m))
        else materials.add(childMaterial)
      })
      geometries.forEach(geometry => geometry.dispose())
      materials.forEach(materialValue => {
        if (Array.isArray(materialValue)) materialValue.forEach(m => m.dispose())
        else materialValue.dispose()
      })
      bubbleTexture?.dispose()
      if (bubble) (bubble.material as THREE.SpriteMaterial).dispose()
    },
  }
}
