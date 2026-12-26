/**
 * Pure validation logic for `npm run assets:check` (Pack 2b / C2).
 * No filesystem access here — the CLI wraps these functions so the rules
 * are unit-testable from the frontend suite (assetPackages.test.ts).
 *
 * Bone aliases mirror `frontend/src/lib/avatarRig.ts` (RIG_JOINTS); keep in
 * sync — the frontend test asserts the shared joint names.
 */

export const REQUIRED_JOINTS = ['hips', 'spine', 'head', 'armL', 'armR', 'legL', 'legR']

const BONE_ALIASES = {
  hips: ['hips', 'pelvis', 'avatarbody'],
  spine: ['spine', 'spine1', 'spine2', 'chest', 'upperchest', 'avatarbody'],
  head: ['head', 'avatarhead'],
  armL: ['leftarm', 'leftupperarm', 'upperarml', 'armleft', 'larm', 'upperarmleft', 'avatararmleft'],
  armR: ['rightarm', 'rightupperarm', 'upperarmr', 'armright', 'rarm', 'upperarmright', 'avatararmright'],
  legL: ['leftupleg', 'leftupperleg', 'leftthigh', 'thighl', 'upperlegl', 'legleft', 'lupleg', 'thighleft', 'avatarlegleft'],
  legR: ['rightupleg', 'rightupperleg', 'rightthigh', 'thighr', 'upperlegr', 'legright', 'rupleg', 'thighright', 'avatarlegright'],
}

/** "mixamorig:LeftArm" → "leftarm" (same normalisation as avatarRig.ts). */
export function normaliseBoneName(name) {
  const base = String(name).split(/[:|]/).pop() ?? ''
  return base.toLowerCase().replace(/[^a-z0-9]/g, '')
}

/** Licence file names accepted at a pack root (case-insensitive).
 *  Deliberately strict: `LICENCE.txt.bak` must NOT count (R2 C2 catch). */
export function isLicenceFileName(name) {
  return /^(licence|license|copying)(\.(txt|md))?$/i.test(name)
}

/**
 * Parse a GLB container (magic/version/length + JSON chunk) to a glTF doc.
 * Returns { doc } or { error } — never throws.
 */
export function parseGlb(buffer) {
  if (!buffer || buffer.byteLength < 20) return { error: 'file too small to be a GLB' }
  const view = new DataView(buffer.buffer ?? buffer, buffer.byteOffset ?? 0, buffer.byteLength)
  const magic = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3))
  if (magic !== 'glTF') return { error: 'missing glTF magic header' }
  const version = view.getUint32(4, true)
  if (version !== 2) return { error: `unsupported GLB version ${version}` }
  const declared = view.getUint32(8, true)
  if (declared !== buffer.byteLength) return { error: `GLB length field ${declared} != file size ${buffer.byteLength}` }
  const chunkLen = view.getUint32(12, true)
  const chunkType = String.fromCharCode(view.getUint8(16), view.getUint8(17), view.getUint8(18), view.getUint8(19))
  if (chunkType !== 'JSON') return { error: 'first GLB chunk is not JSON' }
  try {
    const bytes = new Uint8Array(buffer.buffer ?? buffer, (buffer.byteOffset ?? 0) + 20, chunkLen)
    const text = new TextDecoder().decode(bytes)
    return { doc: JSON.parse(text) }
  } catch (err) {
    return { error: `JSON chunk parse failed: ${err.message}` }
  }
}

function trianglesForDoc(doc) {
  let triangles = 0
  const accessors = doc.accessors ?? []
  for (const mesh of doc.meshes ?? []) {
    for (const prim of mesh.primitives ?? []) {
      const posAcc = accessors[prim.attributes?.POSITION]
      const idxAcc = prim.indices !== undefined ? accessors[prim.indices] : undefined
      const count = idxAcc?.count ?? posAcc?.count ?? 0
      // count/3 is the budget figure (loaders draw strips/fans as triangles).
      triangles += Math.floor(count / 3)
    }
  }
  return triangles
}

function rigJointsForDoc(doc) {
  const nodeNames = (doc.nodes ?? []).map(n => normaliseBoneName(n.name ?? ''))
  const found = []
  const missing = []
  for (const joint of REQUIRED_JOINTS) {
    const hit = BONE_ALIASES[joint].some(alias => nodeNames.includes(alias))
    ;(hit ? found : missing).push(joint)
  }
  return { found, missing }
}

/**
 * Validate one parsed glTF document.
 * Returns { ok, errors, warnings, stats } where ok=false only for hard
 * failures (unusable structure / unusable rig when skinned). Triangle and
 * texture budgets are warnings so a heavy-but-valid pack is reported, not
 * silently dropped.
 */
export function validateGltf(doc, { triangleWarn = 150_000, textureWarn = 4096 } = {}) {
  const errors = []
  const warnings = []
  if (!doc || typeof doc !== 'object') errors.push('document is not an object')
  if (!doc?.asset?.version) errors.push('missing asset.version')
  if (!Array.isArray(doc?.scenes) || doc.scenes.length === 0) errors.push('no scenes defined')
  const skins = doc?.skins ?? []
  const triangles = trianglesForDoc(doc ?? {})
  const images = doc?.images ?? []
  if (triangles > triangleWarn) warnings.push(`triangle count ${triangles} exceeds warning budget ${triangleWarn}`)
  // Texture dimensions: embedded images via bufferViews can't be sized from
  // JSON alone; external images may carry no size either. Report inventory
  // and warn on pixel estimates when dimensions are declared (extensions).
  let oversized = 0
  for (const img of images) {
    const w = img.width ?? img.extensions?.KHR_texture_transform?.width
    const h = img.height ?? img.extensions?.KHR_texture_transform?.height
    if (w && h && Math.max(w, h) > textureWarn) oversized++
  }
  if (oversized > 0) warnings.push(`${oversized} image(s) exceed ${textureWarn}px on a side`)
  let rig = null
  if (skins.length > 0) {
    rig = rigJointsForDoc(doc)
    if (rig.missing.length > 0) {
      errors.push(`skinned model is missing rig joints: ${rig.missing.join(', ')}`)
    }
  }
  return {
    ok: errors.length === 0,
    errors,
    warnings,
    stats: {
      triangles,
      meshes: (doc?.meshes ?? []).length,
      skins: skins.length,
      joints: skins.reduce((sum, s) => sum + (s.joints?.length ?? 0), 0),
      images: images.length,
      rigFound: rig?.found ?? [],
      rigMissing: rig?.missing ?? [],
    },
  }
}

/** Classify loose files in a pack by role for the manifest/licence rows. */
export function classifyPackFiles(names) {
  const out = { glb: [], gltf: [], hdri: [], textures: [], other: [] }
  for (const name of names) {
    const lower = name.toLowerCase()
    if (lower.endsWith('.glb')) out.glb.push(name)
    else if (lower.endsWith('.gltf')) out.gltf.push(name)
    else if (lower.endsWith('.hdr')) out.hdri.push(name)
    else if (/\.(png|jpe?g|webp)$/.test(lower)) out.textures.push(name)
    else out.other.push(name)
  }
  return out
}

/** Pack verdict: licence present + every model file valid. */
export function packVerdict({ hasLicence, models }) {
  if (!hasLicence) return 'missing-licence'
  if (models.some(m => !m.ok)) return 'invalid'
  return 'ok'
}
