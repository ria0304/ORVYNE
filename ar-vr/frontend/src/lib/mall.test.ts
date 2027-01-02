import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { createPlayer, emptyInput, stepPlayer, type PlayerOptions } from './player'
import { resolveCollisions } from './collision'
import { MALL_DEPTH, MALL_FLOOR_HEIGHT, MALL_STORES, MALL_WIDTH, createMall, mallLocalColliders, mallSurfaceHeight, nearestShopfront, storeContains, storeSlotKey } from './mall'
import { nearestVenue } from './district'
import { planCity } from './city'

const FH = MALL_FLOOR_HEIGHT
const opts = (extra: Partial<PlayerOptions> = {}): PlayerOptions => ({ canJump: true, canSprint: false, canCrouch: false, worldLimit: 500, ...extra })

function walk(start: THREE.Vector3, yaw: number, seconds: number, forward = true, extra: Partial<PlayerOptions> = {}) {
  const p = createPlayer()
  p.position.copy(start)
  p.yaw = yaw
  const input = { ...emptyInput(), forward }
  const colliders = mallLocalColliders()
  const o = opts({ groundHeight: mallSurfaceHeight, ...extra })
  for (let i = 0; i < seconds * 60; i++) stepPlayer(p, input, 1 / 60, o, colliders)
  return p
}

describe('mall surfaces', () => {
  it('is flat ground outside the footprint', () => {
    expect(mallSurfaceHeight(MALL_WIDTH, 0, 0)).toBe(0)
    expect(mallSurfaceHeight(0, MALL_DEPTH, 20)).toBe(0)
  })
  it('exposes three floors and an open atrium void', () => {
    expect(mallSurfaceHeight(-18, 0, FH)).toBeCloseTo(FH)
    expect(mallSurfaceHeight(-18, 0, FH * 2)).toBeCloseTo(FH * 2)
    expect(mallSurfaceHeight(-18, 0, 0)).toBe(0)
    expect(mallSurfaceHeight(0, 0, FH)).toBe(0)
    expect(mallSurfaceHeight(0, 0, FH * 2)).toBe(0)
  })
  it('does not teleport a ground-floor player onto an upper slab', () => {
    expect(mallSurfaceHeight(-18, 0, 0)).toBe(0)
    expect(mallSurfaceHeight(-18, 0, 1.2)).toBe(0)
  })
})

describe('escalators and floors', () => {
  it('carries a player from the ground floor to level 1 by walking the east ramp', () => {
    // yaw = PI makes "forward" move toward +z.
    const p = walk(new THREE.Vector3(9, 0, -13), Math.PI, 5)
    expect(p.position.y).toBeCloseTo(FH, 1)
    expect(p.position.z).toBeGreaterThan(-2)
  })
  it('walks back down the same ramp without hopping', () => {
    const p = walk(new THREE.Vector3(9, FH, -1), 0, 5)
    expect(p.position.y).toBeCloseTo(0, 1)
  })
  it('reaches level 2 from level 1 by the west ramp', () => {
    const p = walk(new THREE.Vector3(-9, FH, 13), 0, 5)
    expect(p.position.y).toBeCloseTo(FH * 2, 1)
  })
  it('keeps a level-1 walker out of the atrium void with railings', () => {
    const p = walk(new THREE.Vector3(0, FH, -9), Math.PI, 4)
    expect(p.position.y).toBeCloseTo(FH, 2)
    expect(p.position.z).toBeLessThan(-6)
  })
  it('lets a ground-floor walker cross the atrium', () => {
    const p = walk(new THREE.Vector3(3.5, 0, -9), Math.PI, 3.2)
    expect(p.position.z).toBeGreaterThan(-6)
    expect(p.position.y).toBe(0)
  })
  it('blocks the ground under the escalators', () => {
    const p = walk(new THREE.Vector3(5, 0, -6), 0, 0.01)
    // walk east into the skirt from the atrium side
    const q = createPlayer()
    q.position.set(5, 0, -6)
    q.yaw = -Math.PI / 2
    const input = { ...emptyInput(), forward: true }
    for (let i = 0; i < 240; i++) stepPlayer(q, input, 1 / 60, opts({ groundHeight: mallSurfaceHeight }), mallLocalColliders())
    expect(p.position.y).toBe(0)
    expect(q.position.x).toBeLessThan(7.2)
    expect(q.position.y).toBe(0)
  })
})

describe('openings', () => {
  it('has a clear 9 m entrance on the front wall', () => {
    const pos = new THREE.Vector3(0, 0, -MALL_DEPTH / 2)
    resolveCollisions(pos, mallLocalColliders())
    expect(Math.abs(pos.x)).toBeLessThan(1e-6)
    expect(Math.abs(pos.z + MALL_DEPTH / 2)).toBeLessThan(1e-6)
  })
  it('blocks the front wall beside the entrance', () => {
    const pos = new THREE.Vector3(10, 0, -MALL_DEPTH / 2)
    resolveCollisions(pos, mallLocalColliders())
    expect(Math.abs(pos.z + MALL_DEPTH / 2)).toBeGreaterThan(0.3)
  })
  it('lets a walker into every shop door on every floor', () => {
    for (const s of MALL_STORES) {
      const midZ = -15 + s.row * 10 + 5
      const x = s.side === 'east' ? 12.5 : -12.5
      const pos = new THREE.Vector3(x, 0, midZ)
      resolveCollisions(pos, mallLocalColliders())
      expect(Math.abs(pos.x - x), s.id).toBeLessThan(1e-6)
    }
  })
})

describe('mall placement and stations', () => {
  const plan = planCity(36)
  it('reserves the block south of the district with no generic lots', () => {
    expect(plan.blocks.find(b => b.kind === 'mall')).toBeTruthy()
    const b = plan.blocks.find(x => x.kind === 'mall')!
    expect(plan.lots.some(l => l.cx > b.x0 && l.cx < b.x1 && l.cz > b.z0 && l.cz < b.z1)).toBe(false)
    expect(plan.mall.w).toBeGreaterThan(MALL_WIDTH)
    expect(plan.mall.d).toBeGreaterThan(MALL_DEPTH)
  })
  it('keeps the whole building inside its block', () => {
    const mall = createMall(plan.mall)
    const b = plan.blocks.find(x => x.kind === 'mall')!
    expect(mall.footprint.minX).toBeGreaterThan(b.x0)
    expect(mall.footprint.maxX).toBeLessThan(b.x1)
    expect(mall.footprint.minZ).toBeGreaterThan(b.z0)
    expect(mall.footprint.maxZ).toBeLessThan(b.z1)
    mall.dispose()
  })
  it('wires station shops and keeps WYA out of the public mall', () => {
    const mall = createMall(plan.mall)
    expect(mall.venues.map(v => [v.id, v.station, v.floor]).sort()).toEqual([
      ['mall-atrium', 'workbench', 1], ['mall-music', 'workbench', 0],
      ['mall-tryon', 'fitting-room', 0], ['mall-velaris', 'display case', 2],
    ])
    expect(mall.stores.some(s => /wya/i.test(s.id) || /wya/i.test(s.label))).toBe(false)
    expect(mall.stores.find(s => s.id === 'mall-atelier')?.kind).toBe('shop')
    expect(mall.stores.find(s => s.id === 'mall-jewels')?.kind).toBe('shop')
    mall.dispose()
  })
  it('only offers a station shop on the floor the player is standing on', () => {
    const mall = createMall(plan.mall)
    const velaris = mall.venues.find(v => v.id === 'mall-velaris')!
    const here = { x: velaris.position.x, z: velaris.position.z }
    expect(nearestVenue({ ...here, y: FH * 2 }, mall.venues, 5.2)?.venue.id).toBe('mall-velaris')
    expect(nearestVenue({ ...here, y: FH }, mall.venues, 5.2)).toBeNull()
    mall.dispose()
  })
  it('gives every shop its own slot, so no two shops overlap', () => {
    const keys = MALL_STORES.map(storeSlotKey)
    expect(new Set(keys).size).toBe(keys.length)
    expect(MALL_STORES.length).toBeLessThanOrEqual(18)
  })
  it('exposes an interactive door for every shopfront on its own floor', () => {
    const mall = createMall(plan.mall)
    expect(mall.shopfronts.map(s => s.id).sort()).toEqual(MALL_STORES.map(s => s.id).sort())
    const first = mall.shopfronts.find(s => s.floor === 1 && s.id.startsWith('mall-'))!
    const here = { x: first.position.x, z: first.position.z }
    expect(nearestShopfront({ ...here, y: first.y }, mall.shopfronts, 5.2)?.shop.id).toBe(first.id)
    const ground = nearestShopfront({ ...here, y: 0 }, mall.shopfronts, 5.2)
    expect(ground?.shop.id).not.toBe(first.id)
    if (ground) expect(ground.shop.floor).toBe(0)
    mall.dispose()
  })
  it('tells a shop interior from the concourse and other floors', () => {
    const mall = createMall(plan.mall)
    const shop = mall.shopfronts.find(item => item.id === 'mall-denim')!
    const centre = {
      x: (shop.bounds.minX + shop.bounds.maxX) / 2,
      z: (shop.bounds.minZ + shop.bounds.maxZ) / 2,
      y: shop.y,
    }
    expect(storeContains(shop, centre)).toBe(true)
    expect(storeContains(shop, { x: mall.centre.x, z: mall.centre.z, y: shop.y })).toBe(false)
    expect(storeContains(shop, { ...centre, y: shop.y + FH })).toBe(false)
    mall.dispose()
  })

  it('labels goods shops with clear commercial purpose', () => {
    const shops = MALL_STORES.filter(s => s.kind === 'shop')
    expect(shops.every(s => s.station === null && s.tagline.length > 8)).toBe(true)
  })

  it('maps owned home decor products into placeable inventory items', async () => {
    const { mallProductToInventory, placeableFurnitureType } = await import('./inventory')
    const lamp = mallProductToInventory({ id: 'mall-home-0', name: 'Table Lamp', category: 'home_decor', subcategory: 'lighting', destination: 'batisse', price: 35 })
    expect(lamp?.id).toBe('mall-lamp')
    expect(placeableFurnitureType(lamp as any)).toBe('lamp')
    const plant = mallProductToInventory({ id: 'mall-flora-0', name: 'Desk Plant', category: 'home_decor', subcategory: 'decor', destination: 'batisse', price: 12 })
    expect(placeableFurnitureType(plant as any)).toBe('plant')
  })
  it('translates local colliders and heights to world space', () => {
    const mall = createMall(plan.mall)
    const wx = mall.centre.x - 18, wz = mall.centre.z
    expect(mall.groundHeight(wx, wz, FH)).toBeCloseTo(FH)
    expect(mall.contains(wx, wz)).toBe(true)
    expect(mall.contains(mall.centre.x + 40, mall.centre.z)).toBe(false)
    mall.dispose()
  })
})
