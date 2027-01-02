import { api } from '../../lib/api'
import { createRequestId, type CraftingState, type CraftingStationPayload, type ResourceNodePayload } from '../../lib/crafting'

/**
 * Crafting gateway client: the server is authoritative for nodes, stations,
 * jobs, progression and the inventory stacks they consume/yield. Collect and
 * start-craft first save the player's world position (the server validates
 * interaction distance against it), exactly as the pre-redesign shell did.
 */
export async function loadCraftingState(): Promise<CraftingState> {
  return api<CraftingState>('/api/crafting/state')
}

/** Persist the player's world position so distance validation sees the truth. */
export async function saveNavigationPosition(x: number, z: number): Promise<void> {
  await api('/api/navigation/state', {
    method: 'PUT',
    body: JSON.stringify({ position: { x, y: 1.6, z } }),
  })
}

export async function syncCraftingNodes(nodes: ResourceNodePayload[]): Promise<void> {
  if (!nodes.length) return
  await api('/api/crafting/nodes/sync', {
    method: 'POST',
    body: JSON.stringify({
      nodes: nodes.map(node => ({
        node_id: node.nodeId,
        resource_id: node.resourceId,
        room_id: node.roomId,
        position_x: node.positionX,
        position_y: node.positionY,
        position_z: node.positionZ,
      })),
    }),
  })
}

export async function syncCraftingStations(stations: CraftingStationPayload[]): Promise<void> {
  if (!stations.length) return
  await api('/api/crafting/stations/sync', {
    method: 'POST',
    body: JSON.stringify({
      stations: stations.map(station => ({
        station_id: station.stationId,
        station: station.station,
        room_id: station.roomId,
        position_x: station.positionX,
        position_y: station.positionY,
        position_z: station.positionZ,
      })),
    }),
  })
}

export interface CollectResult {
  quantity: number
  item_id: string
  inventory?: CraftingState['inventory']
  progression?: CraftingState['progression']
  node?: CraftingState['nodes'][number]
}

export async function collectResource(nodeId: string, quantity: number): Promise<CollectResult> {
  return api<CollectResult>('/api/crafting/collect', {
    method: 'POST',
    body: JSON.stringify({ node_id: nodeId, request_id: createRequestId('collect'), quantity }),
  })
}

export async function startCraft(recipeId: string, stationId: string): Promise<unknown> {
  return api('/api/crafting/craft', {
    method: 'POST',
    body: JSON.stringify({ recipe_id: recipeId, station_id: stationId, request_id: createRequestId('craft') }),
  })
}

export async function cancelCraft(jobId: string): Promise<unknown> {
  return api('/api/crafting/craft/cancel', {
    method: 'POST',
    body: JSON.stringify({ job_id: jobId, request_id: createRequestId('cancel') }),
  })
}

export async function completeCraft(jobId: string): Promise<unknown> {
  return api('/api/crafting/craft/complete', {
    method: 'POST',
    body: JSON.stringify({ job_id: jobId, request_id: createRequestId('complete') }),
  })
}
