import * as THREE from 'three'
import type { CityBuildingLayer, BuildingRenderDescriptor } from './cityBuildingLayer'

const VISIBLE_RADIUS = 280

function buildingColor(descriptor: BuildingRenderDescriptor): THREE.Color {
  const hue = ((descriptor.tintSeed % 360) / 360 + 0.08) % 1
  const saturation = 0.22 + ((descriptor.tintSeed >>> 8) % 18) / 100
  const lightness = 0.46 + ((descriptor.tintSeed >>> 16) % 14) / 100
  return new THREE.Color().setHSL(hue, saturation, lightness)
}

function disposeObject(root: THREE.Object3D): void {
  root.traverse(object => {
    const mesh = object as THREE.Mesh
    if (mesh.geometry) mesh.geometry.dispose()
    const material = (mesh as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(item => item.dispose())
    else material?.dispose()
  })
}

export class CityBuildingMeshLayer {
  readonly group = new THREE.Group()
  private readonly meshes = new Map<string, THREE.Group>()
  private readonly unsubscribe: () => void

  constructor(
    private readonly scene: THREE.Scene,
    private readonly layer: CityBuildingLayer,
  ) {
    this.group.name = 'city-buildings'
    this.scene.add(this.group)
    this.unsubscribe = this.layer.subscribe(() => this.sync())
    this.sync()
  }

  sync(): void {
    const descriptors = this.layer.renderDescriptors()
    const nextIds = new Set(descriptors.map(descriptor => descriptor.id))

    for (const [id, group] of this.meshes) {
      if (nextIds.has(id)) continue
      this.group.remove(group)
      disposeObject(group)
      this.meshes.delete(id)
    }

    for (const descriptor of descriptors) {
      const existing = this.meshes.get(descriptor.id)
      if (existing) {
        this.updateGroup(existing, descriptor)
        continue
      }
      const group = this.createGroup(descriptor)
      this.meshes.set(descriptor.id, group)
      this.group.add(group)
    }
  }

  updateVisibility(playerX: number, playerZ: number): void {
    const descriptors = new Map(
      this.layer.renderDescriptors().map(descriptor => [descriptor.id, descriptor]),
    )
    for (const [id, group] of this.meshes) {
      const descriptor = descriptors.get(id)
      if (!descriptor) continue
      const dx = descriptor.position.x - playerX
      const dz = descriptor.position.z - playerZ
      group.visible = dx * dx + dz * dz <= VISIBLE_RADIUS * VISIBLE_RADIUS
    }
  }

  private createGroup(descriptor: BuildingRenderDescriptor): THREE.Group {
    const group = new THREE.Group()
    group.name = `city-building:${descriptor.id}`
    group.userData.buildingId = descriptor.id
    this.updateGroup(group, descriptor)
    return group
  }

  private updateGroup(group: THREE.Group, descriptor: BuildingRenderDescriptor): void {
    while (group.children.length) {
      const child = group.children[0]
      group.remove(child)
      disposeObject(child)
    }

    const { width, depth, height, floors } = descriptor
    const bodyColor = buildingColor(descriptor)
    const bodyMaterial = new THREE.MeshStandardMaterial({
      color: bodyColor,
      roughness: 0.72,
      metalness: 0.04,
    })
    const roofMaterial = new THREE.MeshStandardMaterial({
      color: bodyColor.clone().multiplyScalar(0.62),
      roughness: 0.86,
      metalness: 0.02,
    })
    const trimMaterial = new THREE.MeshStandardMaterial({
      color: 0xd8e2ea,
      roughness: 0.38,
      metalness: 0.18,
    })

    const body = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), bodyMaterial)
    body.position.y = height / 2
    body.castShadow = true
    body.receiveShadow = true
    group.add(body)

    const roof = new THREE.Mesh(
      new THREE.BoxGeometry(width + 0.5, 0.34, depth + 0.5),
      roofMaterial,
    )
    roof.position.y = height + 0.17
    roof.castShadow = true
    roof.receiveShadow = true
    group.add(roof)

    const floorHeight = height / Math.max(1, floors)
    const bandCount = Math.min(8, Math.max(1, floors - 1))
    for (let index = 1; index <= bandCount; index++) {
      const band = new THREE.Mesh(
        new THREE.BoxGeometry(width + 0.08, 0.08, depth + 0.08),
        trimMaterial,
      )
      band.position.y = floorHeight * index
      group.add(band)
    }

    const unit = new THREE.Mesh(
      new THREE.BoxGeometry(Math.min(2.2, width * 0.24), 0.7, Math.min(1.8, depth * 0.24)),
      roofMaterial,
    )
    unit.position.set(width * 0.18, height + 0.68, -depth * 0.16)
    unit.castShadow = true
    group.add(unit)

    const edges = new THREE.LineSegments(
      new THREE.EdgesGeometry(body.geometry),
      new THREE.LineBasicMaterial({ color: 0x17202a, transparent: true, opacity: 0.28 }),
    )
    edges.position.copy(body.position)
    group.add(edges)

    group.position.set(descriptor.position.x, 0, descriptor.position.z)
    group.rotation.y = descriptor.rotationY
  }

  dispose(): void {
    this.unsubscribe()
    for (const group of this.meshes.values()) {
      this.group.remove(group)
      disposeObject(group)
    }
    this.meshes.clear()
    this.scene.remove(this.group)
    disposeObject(this.group)
  }
}
