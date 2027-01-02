import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import {
  buildCraftingStationPayloads, buildResourceNodePayloads, createResourceNodeMesh,
  nearestCraftingStation, nearestResourceNode, updateResourceNodeMesh, type CraftingStation, type ResourceNode,
} from './crafting'
import { createFurniture } from './furniture'
import { catalogItems, createInventoryItem } from './inventory'
import type { SpatialRoom } from './portal'

const room = (id: string, functionName: string, x: number): SpatialRoom => ({
  room_id: id,
  room_name: id,
  room_function: functionName,
  polygon: [],
  center: { x, z: 0 },
  width: 8,
  depth: 8,
  floorId: 'ground',
  elevation: 0,
})

const node = (nodeId: string, resourceId: ResourceNode['resource_id'], x: number, available: boolean): ResourceNode => ({
  node_id: nodeId,
  resource_id: resourceId,
  room_id: 'kitchen',
  position: { x, y: 0.28, z: 0 },
  available,
  ready_at: null,
  seconds_remaining: 0,
  generation: 0,
})

describe('crafting world layout', () => {
  it('derives stable resource nodes from room functions', () => {
    const rooms = [room('kitchen', 'kitchen', 0), room('living', 'living', 10)]
    const first = buildResourceNodePayloads(rooms)
    const second = buildResourceNodePayloads(rooms)
    expect(first.map(entry => entry.nodeId)).toEqual(second.map(entry => entry.nodeId))
    expect(first.map(entry => entry.resourceId)).toContain('clay')
    expect(first.map(entry => entry.resourceId)).toContain('fabric')
    expect(first.every(entry => entry.positionX >= -100 && entry.positionX <= 100)).toBe(true)
  })

  it('derives station payloads only from crafting furniture', () => {
    const stations = buildCraftingStationPayloads([
      createFurniture('workbench', [1, 0.45, 2], 'kitchen', 'station-kitchen-workbench'),
      createFurniture('lamp', [3, 0.75, 3], 'kitchen'),
    ])
    expect(stations).toHaveLength(1)
    expect(stations[0]).toMatchObject({ stationId: 'station-kitchen-workbench', station: 'workbench', roomId: 'kitchen' })
  })

  it('picks the nearest available resource node', () => {
    const nodes = [node('a', 'wood', 0, false), node('b', 'stone', 2, true), node('c', 'herb', 5, true)]
    expect(nearestResourceNode(new THREE.Vector3(0, 0, 0), nodes)?.node_id).toBe('b')
    expect(nearestResourceNode(new THREE.Vector3(5, 0, 0), nodes)?.node_id).toBe('c')
  })

  it('picks a nearby server-authoritative crafting station', () => {
    const stations: CraftingStation[] = [
      { station_id: 'far', station: 'decorative workshop', room_id: 'kitchen', position: { x: 8, y: 0.45, z: 0 } },
      { station_id: 'near', station: 'workbench', room_id: 'kitchen', position: { x: 2, y: 0.45, z: 0 } },
    ]
    expect(nearestCraftingStation(new THREE.Vector3(0, 0, 0), stations)?.station.station_id).toBe('near')
    expect(nearestCraftingStation(new THREE.Vector3(20, 0, 0), stations)).toBeNull()
  })
})

describe('resource node visuals', () => {
  it('reflects cooldown state without recreating the mesh', () => {
    const mesh = createResourceNodeMesh(node('r1', 'crystal', 0, true))
    const halo = mesh.children.find(child => child instanceof THREE.Mesh && child.geometry instanceof THREE.RingGeometry)
    expect(halo?.visible).toBe(true)
    updateResourceNodeMesh(mesh, node('r1', 'crystal', 0, false))
    expect(mesh.userData.resourceAvailable).toBe(false)
    expect(halo?.visible).toBe(false)
  })

  it('exposes gathered and crafted items in the inventory catalogue', () => {
    const ids = catalogItems().map(entry => entry.id)
    expect(ids).toContain('resource-wood')
    expect(ids).toContain('workbench')
    expect(createInventoryItem('resource-clay', 2).source).toBe('gathered')
    expect(createInventoryItem('workbench').placeable).toBe(true)
  })
})
