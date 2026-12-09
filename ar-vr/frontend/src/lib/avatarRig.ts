import * as THREE from 'three'

/**
 * Phase 2.3 — skeletal rig verification.
 *
 * Both avatar bodies must expose the same seven joints so animation, clothing and jewellery can follow them:
 *  - the built-in parametric avatar (named pivot groups), and
 *  - an uploaded GLB avatar (a glTF skeleton, e.g. Mixamo or Ready Player Me naming).
 * `verifyRig` finds those joints by normalised name and reports exactly what is missing, so a GLB with an unusable
 * skeleton is rejected with a reason rather than silently drawn T-posed.
 */
export const RIG_JOINTS = ['hips', 'spine', 'head', 'armL', 'armR', 'legL', 'legR'] as const
export type RigJoint = typeof RIG_JOINTS[number]

const ALIASES: Record<RigJoint, readonly string[]> = {
  hips: ['hips', 'pelvis', 'avatarbody'],
  spine: ['spine', 'spine1', 'spine2', 'chest', 'upperchest', 'avatarbody'],
  head: ['head', 'avatarhead'],
  armL: ['leftarm', 'leftupperarm', 'upperarml', 'armleft', 'larm', 'upperarmleft', 'avatararmleft'],
  armR: ['rightarm', 'rightupperarm', 'upperarmr', 'armright', 'rarm', 'upperarmright', 'avatararmright'],
  legL: ['leftupleg', 'leftupperleg', 'leftthigh', 'thighl', 'upperlegl', 'legleft', 'lupleg', 'thighleft', 'avatarlegleft'],
  legR: ['rightupleg', 'rightupperleg', 'rightthigh', 'thighr', 'upperlegr', 'legright', 'rupleg', 'thighright', 'avatarlegright'],
}

/** "mixamorig:LeftArm" → "leftarm"; "Armature|Spine_1" → "spine1". */
export function normaliseBoneName(name: string): string {
  const base = name.split(/[:|]/).pop() ?? name
  return base.toLowerCase().replace(/[^a-z0-9]/g, '')
}

export type RigKind = 'parametric' | 'skinned' | 'none'

export interface RigReport {
  ok: boolean
  kind: RigKind
  joints: Partial<Record<RigJoint, THREE.Object3D>>
  missing: RigJoint[]
  /** One line a person can read when the rig is rejected. */
  reason: string | null
}

export function findRigJoints(root: THREE.Object3D): Partial<Record<RigJoint, THREE.Object3D>> {
  const lookup = new Map<string, THREE.Object3D>()
  root.traverse(object => {
    if (!object.name) return
    const key = normaliseBoneName(object.name)
    if (key && !lookup.has(key)) lookup.set(key, object)
  })
  const found: Partial<Record<RigJoint, THREE.Object3D>> = {}
  for (const joint of RIG_JOINTS) {
    for (const alias of ALIASES[joint]) {
      const hit = lookup.get(alias)
      if (hit) { found[joint] = hit; break }
    }
  }
  return found
}

export function verifyRig(root: THREE.Object3D): RigReport {
  let skinned = false
  let bones = 0
  root.traverse(object => {
    if ((object as THREE.SkinnedMesh).isSkinnedMesh) skinned = true
    if ((object as THREE.Bone).isBone) bones += 1
  })
  const joints = findRigJoints(root)
  const missing = RIG_JOINTS.filter(joint => !joints[joint])
  const kind: RigKind = skinned && bones > 0 ? 'skinned' : Object.keys(joints).length ? 'parametric' : 'none'
  // A real GLB must be a skinned mesh with bones; a procedural avatar is allowed to use named pivots.
  const needsSkeleton = kind === 'none' || (kind === 'parametric' && root.name !== 'player-avatar')
  const ok = missing.length === 0 && !needsSkeleton
  let reason: string | null = null
  if (!ok) {
    if (kind === 'none' || (kind === 'parametric' && root.name !== 'player-avatar')) reason = 'The model has no skeleton, so it cannot be animated.'
    else reason = `The skeleton is missing: ${missing.join(', ')}.`
  }
  return { ok, kind, joints, missing, reason }
}

/** Remember each joint's rest rotation so animation can offset from the authored pose. */
export function captureRestPose(joints: RigReport['joints']): Map<THREE.Object3D, THREE.Euler> {
  const rest = new Map<THREE.Object3D, THREE.Euler>()
  for (const joint of Object.values(joints)) if (joint) rest.set(joint, joint.rotation.clone())
  return rest
}

/** Swing the limb joints of a skinned GLB the way the parametric avatar swings its pivots. */
export function poseSkinnedRig(joints: RigReport['joints'], rest: Map<THREE.Object3D, THREE.Euler>, swing: number, airborne: boolean) {
  const set = (joint: THREE.Object3D | undefined, value: number) => {
    if (!joint) return
    const base = rest.get(joint)
    joint.rotation.x = (base?.x ?? 0) + value
  }
  set(joints.armL, airborne ? -0.45 : swing)
  set(joints.armR, airborne ? -0.45 : -swing)
  set(joints.legL, airborne ? 0.35 : -swing)
  set(joints.legR, airborne ? -0.2 : swing)
}

const GLB_URL = /^(https:\/\/|\/|data:(model\/gltf-binary|application\/octet-stream);base64,)/i
export const MAX_GLB_DATA_URL = 8 * 1024 * 1024

/** Only https, same-origin paths or a bounded base64 GLB data URL may be loaded as an avatar body. */
export function isSafeGlbUrl(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0 && value.length <= MAX_GLB_DATA_URL && GLB_URL.test(value.trim()) && !value.includes('..')
}

/** Scale a loaded GLB to the saved height and stand it on the floor. */
export function fitGlbToHeight(scene: THREE.Object3D, heightM: number): void {
  const box = new THREE.Box3().setFromObject(scene)
  const size = box.getSize(new THREE.Vector3())
  if (!(size.y > 0) || !Number.isFinite(size.y)) return
  const scale = heightM / size.y
  scene.scale.multiplyScalar(scale)
  const after = new THREE.Box3().setFromObject(scene)
  scene.position.y -= after.min.y
}
