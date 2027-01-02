/**
 * Renderer/scene bring-up helpers extracted from WorldCanvas (R3 Priority 1:
 * dedicated rendering system). Pure moves — behaviour unchanged.
 *
 * - cullTinyPropShadows: tiny props (<0.35m) do not cast shadows; a large
 *   draw-call saving in the shadow pass for near-zero visual difference.
 * - loadHdriEnvironment: when a licensed CC0 HDRI pack is present in the
 *   asset manifest, use it as image-based lighting; otherwise keep the
 *   procedural sky. Never blocks the world on art. Returns the render
 *   target so the caller can dispose it on unmount.
 */
import * as THREE from 'three'
import { manifestHdriUrl } from '../../lib/assetPackages'

export function cullTinyPropShadows(root: THREE.Object3D): void {
  root.traverse(obj => {
    const mesh = obj as THREE.Mesh
    if (!mesh.isMesh || !mesh.geometry) return
    mesh.geometry.computeBoundingSphere()
    const radius = mesh.geometry.boundingSphere?.radius ?? 0
    const scaleY = Math.abs(mesh.scale.y) || 1
    if (radius * scaleY < 0.35) mesh.castShadow = false
  })
}

export async function loadHdriEnvironment(
  scene: THREE.Scene,
  renderer: THREE.WebGLRenderer,
): Promise<THREE.WebGLRenderTarget | null> {
  const hdriUrl = manifestHdriUrl()
  if (!hdriUrl) return null
  try {
    const { RGBELoader } = await import('three/examples/jsm/loaders/RGBELoader.js')
    const equirect = await new RGBELoader().loadAsync(hdriUrl)
    equirect.mapping = THREE.EquirectangularReflectionMapping
    const pmrem = new THREE.PMREMGenerator(renderer)
    const target = pmrem.fromEquirectangular(equirect)
    scene.environment = target.texture
    equirect.dispose()
    pmrem.dispose()
    return target
  } catch {
    // Fall back to the procedural sky — never block the world on art.
    return null
  }
}
