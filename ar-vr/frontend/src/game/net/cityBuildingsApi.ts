import { api, qs } from '../../lib/api'

/**
 * Gateway client for constructed city buildings
 * (`GET /api/world/city/buildings`).
 *
 * Every completed construction project is a `CityBuilding` row whose
 * `metadata` carries the deterministic lot geometry assigned by
 * `app/world/construction_geometry.py` (x/z, rotation, footprint, asset).
 * The city-building layer turns these DTOs into render descriptors and
 * collision segments. The API stays a thin transport: geometry validation
 * and tolerance live in `game/world/cityBuildingLayer.ts`.
 */

export interface CityBuildingFootprintDTO {
  width?: number
  depth?: number
  floors?: number
  height?: number
  collision_radius?: number
}

export interface CityBuildingGeometryDTO {
  x?: number
  z?: number
  rotation?: number
  footprint?: CityBuildingFootprintDTO
  asset_key?: string
  geometry_revision?: number
  geometry_day?: number
  [key: string]: unknown
}

export interface CityBuildingDTO {
  building_id: string
  district_id?: string
  destination_id?: string
  name?: string
  building_type?: string
  level?: number
  status?: string
  capacity?: number
  residents?: number
  jobs?: number
  condition?: number
  construction_started_day?: number | null
  completed_day?: number | null
  owner_user_id?: string | null
  metadata?: CityBuildingGeometryDTO | Record<string, unknown> | null
}

export interface CityBuildingQuery {
  districtId?: string
  destinationId?: string
  status?: string
}

export async function listCityBuildings(query: CityBuildingQuery = {}): Promise<CityBuildingDTO[]> {
  const suffix = qs({
    district_id: query.districtId,
    destination_id: query.destinationId,
    status: query.status,
  })
  const response = await api<{ buildings?: CityBuildingDTO[] }>(
    `/api/world/city/buildings${suffix}`,
  )
  return Array.isArray(response?.buildings) ? response.buildings : []
}
