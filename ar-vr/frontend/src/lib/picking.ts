import * as THREE from 'three'

export type InteractivePickKind = 'wardrobe' | 'furniture' | 'jewellery' | 'resource' | 'npc' | 'mall-product'

export interface InteractivePick {
  kind: InteractivePickKind
  id: string | null
  object: THREE.Object3D
}

function tagFor(object: THREE.Object3D | null): Omit<InteractivePick, 'object'> | null {
  for (let current: THREE.Object3D | null = object; current; current = current.parent) {
    const data = current.userData
    if (data?.wardrobeItemId) return { kind: 'wardrobe', id: String(data.wardrobeItemId) }
    if (data?.furnitureId) return { kind: 'furniture', id: String(data.furnitureId) }
    if (data?.resourceNodeId) return { kind: 'resource', id: String(data.resourceNodeId) }
    if (data?.npcId) return { kind: 'npc', id: String(data.npcId) }
    if (data?.mallProductId) return { kind: 'mall-product', id: String(data.mallProductId) }
    if (data?.jewellery === true) return { kind: 'jewellery', id: null }
  }
  return null
}

export function pickInteractive(
  raycaster: THREE.Raycaster,
  roots: readonly THREE.Object3D[],
  occluders: readonly THREE.Object3D[] = [],
): InteractivePick | null {
  for (const root of roots) root.updateMatrixWorld(true)
  for (const root of occluders) root.updateMatrixWorld(true)
  const occluderHits = occluders.length ? raycaster.intersectObjects([...occluders], true) : []
  const nearestOccluder = occluderHits.find(hit => !tagFor(hit.object))?.distance ?? Infinity
  for (const hit of raycaster.intersectObjects([...roots], true)) {
    if (hit.distance > nearestOccluder - 0.01) break
    const tag = tagFor(hit.object)
    if (tag) return { ...tag, object: hit.object }
  }
  return null
}
