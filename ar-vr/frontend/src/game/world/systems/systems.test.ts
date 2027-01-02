import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import {
  computeNearTarget, craftingNearFor, InteractionSystem, nearestVenueInteractiveInfo, npcNearInfo,
  prioritizeNpcOverProps, resolveInteract, seatPromptFor,
} from './InteractionSystem'
import { DESTINATION_SITES, localToWorld, VENUE_DISPOSE_RADIUS, VENUE_PREFETCH_RADIUS } from '../destinations'
import { vehicleCrashed, VehicleController } from './VehicleController'
import { PlayerController } from './PlayerController'
import { WorldStreaming } from './WorldStreaming'
import type { WorldLayout } from '../scene'
import { createPlayer } from '../../../lib/player'
import type { SeatSpot } from '../scene'

const nearBase = {
  sitting: false, driving: false,
  mirrorDistance: 99, studioDistance: 99, trialDistance: 99, boutiqueDistance: 99,
  cafeDistance: 99, wardrobeDistance: 99, rooftopSecretDistance: 99, secretDistance: 99,
  streetSiteNear: false, venueNearKind: null, carDistance: 99, seatNear: null,
}

describe('interaction system (pure proximity)', () => {
  it('keeps the original NearTarget priority order', () => {
    expect(computeNearTarget({ ...nearBase, sitting: true })).toBe('seat')
    expect(computeNearTarget({ ...nearBase, driving: true })).toBe('car')
    expect(computeNearTarget({ ...nearBase, mirrorDistance: 1 })).toBe('mirror')
    expect(computeNearTarget({ ...nearBase, studioDistance: 3 })).toBe('studio')
    expect(computeNearTarget({ ...nearBase, wardrobeDistance: 1, secretDistance: 1 })).toBe('wardrobe')
    expect(computeNearTarget({ ...nearBase, rooftopSecretDistance: 1, secretDistance: 1 })).toBe('rooftop-secret')
    expect(computeNearTarget({ ...nearBase, streetSiteNear: true })).toBe('destination')
    expect(computeNearTarget({ ...nearBase, venueNearKind: 'door' })).toBe('destination')
    expect(computeNearTarget({ ...nearBase, carDistance: 2 })).toBe('car')
    const seat = { id: 's', label: 'Sofa', x: 0, z: 0, yaw: 0, surfaceY: 0.5 }
    expect(computeNearTarget({ ...nearBase, seatNear: seat })).toBe('seat')
    expect(computeNearTarget(nearBase)).toBeNull()
  })

  it('crafting targets sit after wardrobe and before secrets/destination/car', () => {
    const resource = { target: 'resource' as const, id: 'n1', label: 'Collect Forest wood', distance: 1, x: 0, z: 0 }
    const station = { target: 'station' as const, id: 'b1', label: 'Crafting Workbench', station: 'workbench', distance: 1, x: 0, z: 0 }
    expect(computeNearTarget({ ...nearBase, craftingNear: resource })).toBe('resource')
    expect(computeNearTarget({ ...nearBase, craftingNear: station })).toBe('station')
    expect(computeNearTarget({ ...nearBase, craftingNear: resource, wardrobeDistance: 1 })).toBe('wardrobe')
    expect(computeNearTarget({ ...nearBase, craftingNear: resource, sitting: true })).toBe('seat')
    expect(computeNearTarget({ ...nearBase, craftingNear: resource, driving: true })).toBe('car')
    expect(computeNearTarget({ ...nearBase, craftingNear: resource, secretDistance: 1 })).toBe('resource')
  })

  it('craftingNearFor picks the nearer of node vs station and gates by range', () => {
    const node = {
      node_id: 'wood-1', resource_id: 'wood' as const, room_id: 'kitchen',
      position: { x: 1, y: 0.28, z: 0 }, available: true, ready_at: null, seconds_remaining: 0, generation: 0,
    }
    const bench = {
      station_id: 'bench-1', station: 'workbench' as const, room_id: 'kitchen',
      position: { x: 2.5, y: 0.45, z: 0 },
    }
    expect(craftingNearFor({ x: 0, z: 0 }, [node], [bench])).toMatchObject({
      target: 'resource', id: 'wood-1', label: 'Collect Forest wood', x: 0, z: 0,
    })
    expect(craftingNearFor({ x: 2.4, z: 0 }, [node], [bench])).toMatchObject({
      target: 'station', id: 'bench-1', label: 'Crafting Workbench', station: 'workbench',
    })
    // Unavailable (regrowing) nodes are never prompted.
    expect(craftingNearFor({ x: 0, z: 0 }, [{ ...node, available: false }], [])).toBeNull()
    // Out of reach entirely.
    expect(craftingNearFor({ x: 40, z: 40 }, [node], [bench])).toBeNull()
    expect(craftingNearFor({ x: 0, z: 0 }, [], [])).toBeNull()
  })

  it('seat prompts follow driving/sitting/car/seat state', () => {
    const seat = { id: 's', label: 'Sofa', x: 0, z: 0, yaw: 0, surfaceY: 0.5 }
    expect(seatPromptFor({ driving: true, sitting: false, next: 'car', seatNear: seat })).toBe('Park the car')
    expect(seatPromptFor({ driving: false, sitting: true, next: 'seat', seatNear: null })).toBe('Stand up')
    expect(seatPromptFor({ driving: false, sitting: false, next: 'seat', seatNear: seat })).toBe('Sit · Sofa')
    expect(seatPromptFor({ driving: false, sitting: false, next: null, seatNear: null })).toBeNull()
  })

  it('an NPC outranks a parked car or an empty chair, but not driving/sitting or explicit targets', () => {
    // Near a parked cruiser or an unoccupied seat, talking to the NPC wins.
    expect(prioritizeNpcOverProps('car', true, { sitting: false, driving: false })).toBeNull()
    expect(prioritizeNpcOverProps('seat', true, { sitting: false, driving: false })).toBeNull()
    // Driving keeps the park prompt; sitting keeps the stand-up prompt.
    expect(prioritizeNpcOverProps('car', true, { sitting: false, driving: true })).toBe('car')
    expect(prioritizeNpcOverProps('seat', true, { sitting: true, driving: false })).toBe('seat')
    // Explicit world targets still win; without an NPC nothing changes.
    expect(prioritizeNpcOverProps('mirror', true, { sitting: false, driving: false })).toBe('mirror')
    expect(prioritizeNpcOverProps('car', false, { sitting: false, driving: false })).toBe('car')
    expect(prioritizeNpcOverProps('seat', false, { sitting: false, driving: false })).toBe('seat')
  })

  it('resolveInteract follows venue → door → target → npc priority', () => {
    const site = DESTINATION_SITES[0]
    const base = {
      isPhoto: false, venueNear: null, streetSiteNear: null,
      playerInsideVenue: false, driving: false, near: null, npcNearId: null,
    } as const
    expect(resolveInteract({ ...base, isPhoto: true, near: 'mirror' }).type).toBe('none')
    expect(resolveInteract({ ...base, venueNear: { destinationId: 'x', key: 'k', kind: 'door', label: 'Door' } }).type).toBe('venue')
    expect(resolveInteract({ ...base, streetSiteNear: site }).type).toBe('enter-site')
    expect(resolveInteract({ ...base, near: 'mirror' })).toEqual({ type: 'target', target: 'mirror' })
    expect(resolveInteract({ ...base, npcNearId: 'ines' })).toEqual({ type: 'npc', npcId: 'ines' })
    expect(resolveInteract(base).type).toBe('none')
  })

  it('nearestVenueInteractiveInfo picks the closest handle in world space', () => {
    const site = DESTINATION_SITES[0]
    const size = { width: 12, depth: 10 }
    // Handles carry blueprint-local coords; the player stands at the near one's world spot.
    const nearWorld = localToWorld(site, size, { x: 1, z: 2 })
    const found = nearestVenueInteractiveInfo(site, size, [
      { key: 'far', kind: 'door', label: 'Far', object: { position: { x: -4, z: -3 } } },
      { key: 'near', kind: 'streetlight', label: 'Near', object: { position: { x: 1, z: 2 } } },
    ], nearWorld)
    expect(found?.key).toBe('near')
    expect(nearestVenueInteractiveInfo(site, size, [], nearWorld)).toBeNull()
  })
})

describe('vehicle + player controllers', () => {
  it('vehicleCrashed only fires from fast to stopped', () => {
    expect(vehicleCrashed(10, 0)).toBe(true)
    expect(vehicleCrashed(3, 0)).toBe(false)
    expect(vehicleCrashed(10, 2)).toBe(false)
  })

  it('VehicleController toggles driving and parks at the player spot', () => {
    const scene = new THREE.Scene()
    const player = createPlayer(new THREE.Vector3(0, 0, 8))
    const visibility: boolean[] = []
    const changes: { driving: boolean }[] = []
    const vehicle = new VehicleController(scene, new THREE.Vector3(2, 0, 8), player, {
      setAvatarVisible: v => visibility.push(v),
      onDrivingChange: d => changes.push({ driving: d }),
    })
    player.position.set(2.5, 0, 8)
    vehicle.updateCarNear()
    expect(vehicle.carNear).toBe(true)
    vehicle.toggle(() => undefined)
    expect(vehicle.driving).toBe(true)
    expect(visibility).toContain(false)
    vehicle.toggle(() => undefined)
    expect(vehicle.driving).toBe(false)
    expect(vehicle.snapshot().driving).toBe(false)
    expect(changes.map(c => c.driving)).toEqual([true, false])
    vehicle.dispose()
  })

  it('VehicleController hydrates from the server session and posts enter/exit/release', async () => {
    const scene = new THREE.Scene()
    const player = createPlayer(new THREE.Vector3(0, 0, 8))
    const posts: { action: string; snap: unknown }[] = []
    const vehiclePort = {
      postSession: async (action: string, snap: unknown) => { posts.push({ action, snap }); return {} },
    }
    const vehicle = new VehicleController(scene, new THREE.Vector3(2, 0, 8), player, {
      setAvatarVisible: () => undefined,
      vehiclePort,
    })
    vehicle.hydrateFromServer({ parked: false, position: [7, 0, -3], yaw: 0.7 })
    expect(vehicle.driving).toBe(true)
    expect(vehicle.snapshot()).toMatchObject({ driving: true, x: 7, z: -3, yaw: 0.7 })
    vehicle.toggle(() => undefined) // park + exit
    expect(posts.map(p => p.action)).toContain('exit')
    vehicle.dispose()
    expect(posts.map(p => p.action)).toContain('release')
  })

  it('VehicleController steps out when the server reports the cruiser parked', () => {
    const scene = new THREE.Scene()
    const player = createPlayer(new THREE.Vector3(0, 0, 8))
    const visibility: boolean[] = []
    const changes: boolean[] = []
    const vehicle = new VehicleController(scene, new THREE.Vector3(2, 0, 8), player, {
      setAvatarVisible: v => visibility.push(v),
      onDrivingChange: d => changes.push(d),
    })
    vehicle.hydrateFromServer({ parked: false, position: [7, 0, -3], yaw: 0.7 })
    expect(vehicle.driving).toBe(true)
    // Another device parked it (or the server swept a stale session).
    vehicle.hydrateFromServer({ parked: true, position: [7, 0, -3], yaw: 0.7 })
    expect(vehicle.driving).toBe(false)
    expect(changes).toEqual([true, false])
    expect(visibility.at(-1)).toBe(true)
    vehicle.dispose()
  })

  it('PlayerController sits, reports, and stands back up offset from the seat', () => {
    const scene = new THREE.Scene()
    const reported: ({ x: number; z: number; label: string } | null)[] = []
    const seat: SeatSpot = { id: 'sofa', label: 'Sofa', x: 5, z: 5, yaw: 0, surfaceY: 0.5 }
    const controller = new PlayerController(scene, {
      spawn: new THREE.Vector3(0, 0, 8),
      avatar: { type: 'human', primary: 0x111111, secondary: 0x222222 },
      look: null,
      seats: [seat],
      onSeatChange: s => reported.push(s),
    })
    controller.sitDown(seat)
    expect(controller.sittingSeat?.label).toBe('Sofa')
    expect(controller.player.position.x).toBe(5)
    controller.reportSeat()
    expect(reported.at(-1)).toMatchObject({ label: 'Sofa' })
    controller.standUp()
    expect(controller.sittingSeat).toBeNull()
    expect(controller.player.position.z).toBeCloseTo(4.35, 5)
    controller.dispose()
  })
})

describe('unified npc proximity (lane + venue sources)', () => {
  it('lane info is tagged source=lane; venue info passes through with source=venue', () => {
    const seen: unknown[] = []
    const system = new InteractionSystem({
      onNear: () => undefined,
      onVenueNear: () => undefined,
      onSeatPrompt: () => undefined,
      onNpcNear: info => seen.push(info),
    })
    const baseCtx = {
      paused: false, isPlayMode: true, transitioning: false, isPhoto: false, driving: false,
      playerInsideVenue: true, player: { x: 0, y: 0, z: 0 }, destinationSites: [],
      carDistance: 99, sitting: null, seatNear: null,
      distances: { mirror: 99, studio: 99, trial: 99, boutique: 99, cafe: 99, wardrobe: 99, secret: 99, rooftopSecret: 99 },
      insideVenue: null, npcNear: null,
      venueNpcNear: { id: 'juno', name: 'Juno', line: 'Welcome in.', activity: 'shopkeeping', x: 1, z: 1, source: 'venue' as const },
      clock: { hour: 12, label: '12:00', weather: 'clear', isNight: false, dayIndex: 0, elapsed: 0, season: 'spring', timeOfDay: 0.5, wind: 0 },
      lunaAccessory: null, heardBond: null,
    }
    system.update(baseCtx as never)
    expect(system.npcNearSource).toBe('venue')
    expect(seen.at(-1)).toMatchObject({ id: 'juno', source: 'venue' })
    expect(system.npcNearInfo?.name).toBe('Juno')
  })

  it('keeps a venue inhabitant talkable while they are on the street outside', () => {
    const seen: unknown[] = []
    const system = new InteractionSystem({
      onNear: () => undefined,
      onVenueNear: () => undefined,
      onSeatPrompt: () => undefined,
      onNpcNear: info => seen.push(info),
    })
    const venueNpc = { id: 'juno', name: 'Juno', line: 'Welcome in.', activity: 'shopkeeping', x: 1, z: 1, source: 'venue' as const }
    const laneNpc = {
      npc: { id: 'ines', name: 'Ines' } as never,
      distance: 1,
      x: 1.2,
      z: 1,
    }
    const baseCtx = {
      paused: false, isPlayMode: true, transitioning: false, isPhoto: false, driving: false,
      playerInsideVenue: false, player: { x: 0, y: 0, z: 0 }, destinationSites: [],
      carDistance: 99, sitting: null, seatNear: null,
      distances: { mirror: 99, studio: 99, trial: 99, boutique: 99, cafe: 99, wardrobe: 99, secret: 99, rooftopSecret: 99 },
      insideVenue: null, npcNear: laneNpc, venueNpcNear: venueNpc,
      clock: { hour: 12, label: '12:00', weather: 'clear', isNight: false, dayIndex: 0, elapsed: 0, season: 'spring', timeOfDay: 0.5, wind: 0 },
      lunaAccessory: null, heardBond: null,
    }

    system.update(baseCtx as never)

    expect(system.npcNearSource).toBe('venue')
    expect(seen.at(-1)).toMatchObject({ id: 'juno', source: 'venue' })
  })

  it('Talk to NPC wins over a parked car or nearby empty chair in the live update', () => {
    const near: unknown[] = []
    const prompts: unknown[] = []
    const system = new InteractionSystem({
      onNear: target => near.push(target),
      onVenueNear: () => undefined,
      onSeatPrompt: prompt => prompts.push(prompt),
      onNpcNear: () => undefined,
    })
    const venueNpc = { id: 'juno', name: 'Juno', line: 'Welcome in.', activity: 'shopkeeping', x: 1, z: 1, source: 'venue' as const }
    const seat = { id: 's', label: 'Chair', x: 0, z: 0, yaw: 0, surfaceY: 0.5 }
    const baseCtx = {
      paused: false, isPlayMode: true, transitioning: false, isPhoto: false, driving: false,
      playerInsideVenue: false, player: { x: 0, y: 0, z: 0 }, destinationSites: [],
      carDistance: 2, sitting: null, seatNear: seat,
      distances: { mirror: 99, studio: 99, trial: 99, boutique: 99, cafe: 99, wardrobe: 99, secret: 99, rooftopSecret: 99 },
      insideVenue: null, npcNear: null, venueNpcNear: venueNpc,
      clock: { hour: 12, label: '12:00', weather: 'clear', isNight: false, dayIndex: 0, elapsed: 0, season: 'spring', timeOfDay: 0.5, wind: 0 },
      lunaAccessory: null, heardBond: null,
    }

    // Baseline (no NPC): the car prompt is selected as before.
    system.update({ ...baseCtx, venueNpcNear: null } as never)
    expect(system.near).toBe('car')
    expect(prompts.at(-1)).toBe('Drive the car')

    // With the NPC in talk range, the parked car no longer shadows them.
    system.update(baseCtx as never)
    expect(system.near).toBeNull()
    expect(system.npcNearId).toBe('juno')
    expect(near.at(-1)).toBeNull()
    expect(prompts.at(-1)).toBeNull()

    // Without the NPC the car prompt returns.
    system.update({ ...baseCtx, venueNpcNear: null } as never)
    expect(system.near).toBe('car')

    // While seated, E still stands up instead of silently talking past the chair.
    system.update({ ...baseCtx, sitting: seat } as never)
    expect(system.near).toBe('seat')
    expect(prompts.at(-1)).toBe('Stand up')
  })
})

describe('WorldStreaming venue residency', () => {
  function buildStreaming() {
    const scene = new THREE.Scene()
    const player = createPlayer(new THREE.Vector3(0, 0, 9))
    const portal = new THREE.Mesh()
    const layout = {
      colliders: [],
      destinationSites: DESTINATION_SITES,
      districtPortals: new Map([[DESTINATION_SITES[0].destinationId, portal]]),
    } as unknown as WorldLayout
    const streaming = new WorldStreaming({
      scene,
      layout,
      player,
      worldObjects: {
        list: async () => [],
        interact: async () => ({
          object_key: 'unused', location_id: 'lane', kind: 'door', state: {},
          interaction_count: 0, version: 1,
        }),
      },
      onPlace: () => undefined,
      onNotice: () => undefined,
      onVenueInteract: () => undefined,
      onVenueObjectChange: () => undefined,
      onVenueNearCleared: () => undefined,
      onPortalFade: () => undefined,
      isDriving: () => false,
      parkCarIfDriving: () => undefined,
      sitOnSeat: () => undefined,
      standUpIfSeated: () => undefined,
      clearSeat: () => undefined,
      snapFollowers: () => undefined,
      getElapsed: () => 0,
      getCameraMode: () => 'follow',
      getVehicleSnapshot: () => ({ driving: false, x: 0, z: 0, yaw: 0 }),
      getCompanionPositions: () => ({
        luna: { x: player.position.x + 1, z: player.position.z },
        pet: { x: player.position.x - 1, z: player.position.z },
      }),
      getSeated: () => null,
    })
    return { scene, player, portal, streaming }
  }

  it('guided exit returns to the active venue returnSpot and survives the door transition', () => {
    const { player, portal, streaming } = buildStreaming()
    const site = DESTINATION_SITES[0]
    const custom = {
      x: site.entrance.x + site.outward.x * 4.2,
      z: site.entrance.z + site.outward.z * 4.2,
      yaw: site.returnSpot.yaw,
    }
    streaming.enterDestination(site, { returnSpot: custom })
    expect(streaming.playerInsideVenue).toBe(true)
    expect(streaming.activeVenue?.returnSpot).toEqual(custom)
    expect(portal.visible).toBe(false)
    streaming.useVenueInteractive({
      destinationId: site.destinationId, key: 'exit', kind: 'exit', label: 'Exit',
    })
    for (let i = 0; i < 400 && streaming.guidedActive; i++) streaming.stepGuidedMove(0.05)
    expect(streaming.guidedActive).toBe(false)
    expect(streaming.playerInsideVenue).toBe(false)
    expect(player.position.x).toBeCloseTo(custom.x, 3)
    expect(player.position.z).toBeCloseTo(custom.z, 3)
    streaming.dispose()
    expect(portal.visible).toBe(true)
  })

  it('guided exit completes in one step when a slow frame spans the whole walk', () => {
    const { player, streaming } = buildStreaming()
    const site = DESTINATION_SITES[0]
    const custom = {
      x: site.entrance.x + site.outward.x * 4.2,
      z: site.entrance.z + site.outward.z * 4.2,
      yaw: site.returnSpot.yaw,
    }
    streaming.enterDestination(site, { returnSpot: custom })
    streaming.useVenueInteractive({
      destinationId: site.destinationId, key: 'exit', kind: 'exit', label: 'Exit',
    })
    streaming.stepGuidedMove(5)
    expect(streaming.guidedActive).toBe(false)
    expect(streaming.playerInsideVenue).toBe(false)
    expect(player.position.x).toBeCloseTo(custom.x, 3)
    expect(player.position.z).toBeCloseTo(custom.z, 3)
    streaming.dispose()
  })

  it('keeps a venue resident for hysteresis, deactivates beyond dispose range, and reuses it on return', () => {
    const { scene, player, streaming } = buildStreaming()
    const site = DESTINATION_SITES[1]
    const atDistance = (d: number) => {
      player.position.set(site.entrance.x + site.outward.x * d, 0, site.entrance.z + site.outward.z * d)
    }
    atDistance(0)
    streaming.manageVenueStreaming()
    expect(streaming.activeVenue?.site.destinationId).toBe(site.destinationId)
    const venueGroups = () => scene.children.filter(child => child.name.startsWith('venue:'))
    const built = venueGroups().length
    expect(built).toBe(1)

    // > prefetch radius but still < dispose radius, with no nearer venue.
    player.position.set(62, 0, 21.5)
    expect(Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z))
      .toBeGreaterThan(VENUE_PREFETCH_RADIUS)
    streaming.manageVenueStreaming()
    expect(streaming.activeVenue?.site.destinationId).toBe(site.destinationId)

    player.position.set(0, 0, 9)
    expect(Math.hypot(player.position.x - site.entrance.x, player.position.z - site.entrance.z))
      .toBeGreaterThan(VENUE_DISPOSE_RADIUS)
    streaming.manageVenueStreaming()
    expect(streaming.activeVenue).toBeNull()
    expect(venueGroups()).toHaveLength(built)

    atDistance(0)
    streaming.manageVenueStreaming()
    expect(streaming.activeVenue?.site.destinationId).toBe(site.destinationId)
    expect(venueGroups()).toHaveLength(built)
    streaming.dispose()
    expect(venueGroups()).toHaveLength(0)
  })
})
