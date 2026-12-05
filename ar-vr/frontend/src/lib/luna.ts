import * as THREE from 'three'
import type { LunaExpression } from './environment'
import type { PlayerState } from './player'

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

const COLORS: Record<LunaExpression, number> = {
  idle: 0x00ffcc,
  happy: 0xffd166,
  thinking: 0x74b9ff,
  walking: 0x55efc4,
  sleepy: 0x6c5ce7,
}

const BASE_COLOR = 0x4a3d67
const JOINT_COLOR = 0x5d5185
const EYE_COLOR = 0x00ffcc

/** Visual scale of Luna's model (the raw model is about 1.2 m tall) and her hover height above the ground she follows over. */
export const LUNA_SCALE = 0.45
export const LUNA_HOVER = 0.5

export function createLuna() {
  const material = new THREE.MeshStandardMaterial({
    color: BASE_COLOR,
    roughness: 0.8,
    metalness: 0.1,
    emissive: 0x2d1f44,
    emissiveIntensity: 0.3,
  })

  const jointMaterial = new THREE.MeshStandardMaterial({
    color: JOINT_COLOR,
    roughness: 0.4,
    metalness: 0.5,
    emissive: 0x1a1530,
    emissiveIntensity: 0.2,
  })

  const eyeMaterial = new THREE.MeshStandardMaterial({
    color: EYE_COLOR,
    emissive: EYE_COLOR,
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

  const mesh = new THREE.Group()
  mesh.name = 'luna'
  mesh.position.y = 0.5
  // Luna is a tiny companion robot: about half a metre tall, hovering near the player's waist.
  mesh.scale.setScalar(LUNA_SCALE)
  mesh.add(
    headOuter, leftEye, leftEyeReflector, rightEye, rightEyeReflector, headRing,
    chest, chettpod, leftArm, rightArm, leftLeg, rightLeg, leftFoot, rightFoot,
  )

  let eyeBlinkTimer = 0
  let reactionTimer = -1
  const playerPositionTarget = new THREE.Vector3()
  const followSide = new THREE.Vector3()
  const followTarget = new THREE.Vector3()
  const followDirection = new THREE.Vector3()
  const followUp = new THREE.Vector3(0, 1, 0)
  let batteryLevel = 100
  const batteryDecayRate = 0.0005
  let currentExpression: LunaExpression | null = null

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
    mesh.rotation.y = Math.sin(time * 0.5) * 0.05
    mesh.position.y = 0.5 + Math.sin(time * 0.8) * 0.02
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
    mesh.position.y = 0.5 + Math.abs(Math.sin(phase * 1.5)) * 0.03
    mesh.position.lerp(playerPositionTarget, 1 - Math.exp(-3 * dt))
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
  }

  function animateReaction(dt: number) {
    if (reactionTimer < 0) return
    reactionTimer += dt
    if (reactionTimer < 0.2) mesh.position.y = 0.5 + 0.01 * Math.sin(reactionTimer * 40)
    else if (reactionTimer < 0.3) mesh.position.y = 0.5 + (reactionTimer - 0.2) * 0.2
    else {
      mesh.position.y = 0.5
      reactionTimer = -1
    }
  }

  function follow(player: PlayerState, dt: number, time: number) {
    followSide.set(0.75, 0, 0.55).applyAxisAngle(followUp, player.yaw)
    followTarget.copy(player.position).add(followSide)
    followTarget.y += LUNA_HOVER + Math.sin(time * 2) * 0.05 + Math.cos(time * 1.5) * 0.03
    playerPositionTarget.copy(followTarget)
    mesh.position.lerp(followTarget, 1 - Math.exp(-3 * dt))
    followDirection.copy(player.position).sub(mesh.position).normalize()
    const angleToPlayer = Math.atan2(-followDirection.z, followDirection.x)
    mesh.rotation.y += (angleToPlayer - mesh.rotation.y) * Math.min(1, 2 * dt)
  }

  function setExpression(expression: LunaExpression) {
    if (currentExpression === expression) return
    currentExpression = expression
    const color = COLORS[expression] ?? COLORS.idle
    material.color.setHex(color)
    material.emissive.setHex(color)
  }

  return {
    mesh,
    setExpression,
    follow,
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
    },
  }
}
