import * as THREE from 'three'
import { DESTINATION_SITES } from './destinations'

/** Shared building prototype geometry: a simplified house shell. */
const buildingGeometry = new THREE.BoxGeometry(8, 6, 8)

/** Shared building material: simple brick-like appearance. */
const buildingMaterial = new THREE.MeshStandardMaterial({
  color: 0xa0522d,
  roughness: 0.7,
  metalness: 0.1,
})

/** Instanced mesh for all neighbourhood buildings. */
export const neighbourhoodBuildingInstancedMesh = new THREE.InstancedMesh(
  buildingGeometry,
  buildingMaterial,
  DESTINATION_SITES.length,
)

/** Apply per-site transformation to the instanced mesh. */
export function applyBuildingInstancing(): void {
  DESTINATION_SITES.forEach((site, index) => {
    const matrix = new THREE.Matrix4()
    const placement = {
      x: site.entrance.x,
      y: 0,
      z: site.entrance.z,
    }
    matrix.makeTranslation(placement.x, placement.y, placement.z)
    neighbourhoodBuildingInstancedMesh.setMatrixAt(index, matrix)
  })
  neighbourhoodBuildingInstancedMesh.instanceMatrix.needsUpdate = true
}