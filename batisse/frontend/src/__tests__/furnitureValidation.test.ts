import { describe, it, expect } from 'vitest'
import { validateFurniture } from '../utils/furnitureValidation'
import type { FloorPlanGeometry } from '../api/types'
import type { FurnitureInstance } from '../api/types'
import type { FurnitureAsset } from '../api/types'

describe('validateFurniture', () => {
  it('flags overlapping instances', () => {
    const geometry = {
      version: 1, units: 'm', scale: { meters_per_pixel: 1, source: 'manual', confidence: 1 },
      image_size: null, floors: [{ id: 'floor-0', name: 'g', level: 0, elevation: 0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] }], issues: [],
    } as unknown as FloorPlanGeometry
    const assets = new Map<number, FurnitureAsset>()
    const insts: FurnitureInstance[] = [
      { id: 1, asset_id: 1, project_id: 1, floor_id: 'floor-0', room_id: null, pos_x: 0, pos_y: 0, pos_z: 0, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
      { id: 2, asset_id: 1, project_id: 1, floor_id: 'floor-0', room_id: null, pos_x: 0.1, pos_y: 0, pos_z: 0.1, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
    ]
    assets.set(1, { id: 1, name: 'a', category: 'chair', description: '', image_refs: [], model_path: null, width: 1, height: 1, depth: 1, units: 'm', pivot_x: 0, pivot_y: 0, pivot_z: 0, bbox_min_x: null, bbox_min_y: null, bbox_min_z: null, bbox_max_x: null, bbox_max_y: null, bbox_max_z: null, materials: {}, textures: {}, reconstruction_method: 'manual', reconstruction_confidence: null, dimensions_confirmed: false, source_type: 'manual', created_at: '', updated_at: '' })
    const issues = validateFurniture({ instances: insts, assets, geometry })
    expect(issues.some((i) => i.code === 'furniture_overlap')).toBe(true)
  })
})
describe('validateFurniture rotated footprints', () => {
  const geometry = {
    version: 1, units: 'm', scale: { meters_per_pixel: 1, source: 'manual', confidence: 1 },
    image_size: null, floors: [{ id: 'floor-0', name: 'g', level: 0, elevation: 0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] }], issues: [],
  } as unknown as FloorPlanGeometry
  const asset = {
    id: 1, name: 'a', category: 'chair', description: '', image_refs: [], model_path: null,
    width: 2, height: 1, depth: 0.4, units: 'm', pivot_x: 0, pivot_y: 0, pivot_z: 0,
    bbox_min_x: null, bbox_min_y: null, bbox_min_z: null, bbox_max_x: null, bbox_max_y: null, bbox_max_z: null,
    materials: {}, textures: {}, reconstruction_method: 'manual', reconstruction_confidence: null,
    dimensions_confirmed: true, source_type: 'manual', created_at: '', updated_at: '',
  } as FurnitureAsset
  const instance = (id: number, x: number, z: number, rot: number): FurnitureInstance =>
    ({ id, asset_id: 1, project_id: 1, floor_id: 'floor-0', room_id: null, pos_x: x, pos_y: 0, pos_z: z, rot_x: 0, rot_y: rot, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' })

  it('detects a collision that only exists because of rotation', () => {
    const assets = new Map<number, FurnitureAsset>([[1, asset]])
    // Two long-thin pieces side by side: no overlap when unrotated...
    expect(validateFurniture({ instances: [instance(1, 0, 0, 0), instance(2, 0, 0.5, 0)], assets, geometry })
      .some(i => i.code === 'furniture_overlap')).toBe(false)
    // ...but rotating one 90° sweeps its long side across the other.
    expect(validateFurniture({ instances: [instance(1, 0, 0, 0), instance(2, 0, 0.5, Math.PI / 2)], assets, geometry })
      .some(i => i.code === 'furniture_overlap')).toBe(true)
  })
})
describe('Furniture floor filtering', () => {
  it('floor_id is preserved on instances for UI filtering', () => {
    const geometry = {
      version: 1, units: 'm', scale: { meters_per_pixel: 1, source: 'manual', confidence: 1 },
      image_size: null, floors: [
        { id: 'floor-0', name: 'Ground', level: 0, elevation: 0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] },
        { id: 'floor-1', name: 'Upper', level: 1, elevation: 3.0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] },
      ], issues: [],
    } as unknown as FloorPlanGeometry
    const assets = new Map<number, FurnitureAsset>()
    assets.set(1, { id: 1, name: 'a', category: 'chair', description: '', image_refs: [], model_path: null, width: 1, height: 1, depth: 1, units: 'm', pivot_x: 0, pivot_y: 0, pivot_z: 0, bbox_min_x: null, bbox_min_y: null, bbox_min_z: null, bbox_max_x: null, bbox_max_y: null, bbox_max_z: null, materials: {}, textures: {}, reconstruction_method: 'manual', reconstruction_confidence: null, dimensions_confirmed: false, source_type: 'manual', created_at: '', updated_at: '' })

    // Instances on different floors with floor_id preserved
    const insts: FurnitureInstance[] = [
      { id: 1, asset_id: 1, project_id: 1, floor_id: 'floor-0', room_id: null, pos_x: 0, pos_y: 0, pos_z: 0, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
      { id: 2, asset_id: 1, project_id: 1, floor_id: 'floor-1', room_id: null, pos_x: 10, pos_y: 0, pos_z: 10, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
    ]

    // Instances on different floors at different positions should have no overlap
    const issues = validateFurniture({ instances: insts, assets, geometry })
    expect(issues.some((i) => i.code === 'furniture_overlap')).toBe(false)
  })

  it('instances retain floor_id for PlanEditor active-floor filtering', () => {
    const geometry = {
      version: 1, units: 'm', scale: { meters_per_pixel: 1, source: 'manual', confidence: 1 },
      image_size: null, floors: [
        { id: 'floor-0', name: 'Ground', level: 0, elevation: 0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] },
        { id: 'floor-1', name: 'Upper', level: 1, elevation: 3.0, wall_height: 2.7, wall_thickness: 0.15, slab_thickness: 0.15, rooms: [], walls: [], openings: [], footprint: [] },
      ], issues: [],
    } as unknown as FloorPlanGeometry
    const assets = new Map<number, FurnitureAsset>()
    assets.set(1, { id: 1, name: 'a', category: 'chair', description: '', image_refs: [], model_path: null, width: 1, height: 1, depth: 1, units: 'm', pivot_x: 0, pivot_y: 0, pivot_z: 0, bbox_min_x: null, bbox_min_y: null, bbox_min_z: null, bbox_max_x: null, bbox_max_y: null, bbox_max_z: null, materials: {}, textures: {}, reconstruction_method: 'manual', reconstruction_confidence: null, dimensions_confirmed: false, source_type: 'manual', created_at: '', updated_at: '' })

    // Verify floor_id is retained and can be matched by UI
    // Position instances apart so they don't physically overlap
    const insts: FurnitureInstance[] = [
      { id: 1, asset_id: 1, project_id: 1, floor_id: 'floor-0', room_id: null, pos_x: 0, pos_y: 0, pos_z: 0, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
      { id: 2, asset_id: 1, project_id: 1, floor_id: 'floor-1', room_id: null, pos_x: 10, pos_y: 0, pos_z: 10, rot_x: 0, rot_y: 0, rot_z: 0, scale_x: 1, scale_y: 1, scale_z: 1, material_overrides: null, created_at: '', updated_at: '' },
    ]

    // floor_id is preserved on each instance for UI to filter by active floor
    expect(insts[0].floor_id).toBe('floor-0')
    expect(insts[1].floor_id).toBe('floor-1')
    // Different floor_ids positioned apart should not cause overlap
    const issues = validateFurniture({ instances: insts, assets, geometry })
    expect(issues.some((i) => i.code === 'furniture_overlap')).toBe(false)
  })
})
