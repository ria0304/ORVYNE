import { describe, expect, it, vi } from 'vitest'
import { GameRuntime } from './gameRuntime'
import type { GameGateway } from './gameGateway'
import { createLaneWorldRuntime } from '../world/worldRuntimeBridge'
import { DESTINATION_SITES } from '../world/destinations'
import type { Look } from '../state/types'

const look: Look = {
  id: 'worn', name: 'Worn', note: '',
  items: [{ slot: 'top', category: 'top', item_id: 'a', name: 'Top', color: '#111111' }],
}

function fakeGateway() {
  const worldPort = {
    interact: vi.fn(async () => ({ state: { on: true }, message: 'ok', changed: true })),
    enterDestination: vi.fn(async () => undefined),
    exitDestination: vi.fn(async () => undefined),
    sendProgression: vi.fn(async () => undefined),
  }
  const gateway = {
    identity: {
      loadAvatar: vi.fn(async () => ({ display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null })),
      saveAvatar: vi.fn(async () => ({ display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null })),
      saveAvatarModel: vi.fn(async (spec: unknown) => spec),
      loadOutfit: vi.fn(async () => ({ saved: true, items: [] })),
      saveOutfit: vi.fn(async () => ({ saved: true, items: [] })),
    },
    progression: {
      loadState: vi.fn(async () => ({
        success: true,
        player: { display_name: 'Rae', avatar_saved: true, style_level: 1, style_xp: 0, next_level_xp: 10, title: 'Newcomer', rank: 'Newcomer', rank_index: 0 },
        wallet: { credits: 7, currency: 'ORV', owned_count: 0 },
        missions: [], active_mission: null, unlocks: [],
      })),
      acceptMission: vi.fn(async () => ({ success: true, mission: null })),
      submitLook: vi.fn(async () => ({ success: true, replayed: false, mission: null, rating: null, rewards: { coins: 0, xp: 0, unlock: null } })),
      talkToNpc: vi.fn(async () => ({ reply: 'hello' })),
    },
    wardrobe: {
      load: vi.fn(async () => [{ item_id: 'w1', name: 'Knit' }]),
      updateItem: vi.fn(async () => undefined),
      deleteItem: vi.fn(async () => undefined),
      recordWear: vi.fn(async () => undefined),
      scanAdd: vi.fn(async () => ({ success: true, source: 'wya', item: { item_id: 'w2', name: 'Scan' }, classification: {} })),
    },
    mall: {
      loadCatalog: vi.fn(async () => []),
      loadOwned: vi.fn(async () => ({})),
      buyClothing: vi.fn(async () => ({ replayed: false })),
    },
    velaris: {
      loadCatalogue: vi.fn(async () => ({ success: true, source: 'velaris', currency: 'ORV', credits: 7, count: 0, pieces: [] })),
      buyPiece: vi.fn(async () => ({ replayed: false })),
      generateMesh: vi.fn(async () => ({ mesh_url: 'https://example.test/p.glb', format: 'glb' })),
      listDesigns: vi.fn(async () => ({})),
    },
    tryon: { loadFitReport: vi.fn(async () => ({ verdict: 'good' })) },
    home: {
      loadBuild: vi.fn(async () => null),
      loadVisitedBuild: vi.fn(async () => null),
      saveBuild: vi.fn(async () => null),
      proposeMoodboard: vi.fn(async () => ({})),
      hostHousewarming: vi.fn(async () => ({})),
      uploadFloorPlan: vi.fn(async () => []),
    },
    world: { ...worldPort, loadJourney: vi.fn(), loadSessions: vi.fn(), loadActivityCompletions: vi.fn(), completeActivity: vi.fn() },
    worldObjects: { list: vi.fn(async () => []), interact: vi.fn(async () => ({ state: {} })) },
    social: { listPets: vi.fn(async () => []), claimGardenSecret: vi.fn(), claimRooftopSecret: vi.fn() },
    captures: { list: vi.fn(async () => []), save: vi.fn(async () => undefined) },
    style: { getForecast: vi.fn(), generateMagazine: vi.fn(), getColourSeason: vi.fn() },
    luna: { companion: vi.fn(), briefing: vi.fn(), proactive: vi.fn(), setZone: vi.fn() },
  }
  return { gateway: gateway as unknown as GameGateway, raw: gateway, worldPort }
}

function makeRuntime() {
  const { gateway, raw, worldPort } = fakeGateway()
  const world = createLaneWorldRuntime({ services: worldPort })
  const runtime = new GameRuntime({ gateway, world })
  return { runtime, raw, worldPort }
}

describe('GameRuntime coordinator', () => {
  it('forwards destination enter/exit to the world runtime + gateway port', async () => {
    const { runtime, worldPort } = makeRuntime()
    const site = DESTINATION_SITES[0]
    runtime.dispatch({
      type: 'destination.entered',
      place: { destinationId: site.destinationId, name: site.name, category: site.category, returnSpot: site.returnSpot },
    })
    expect(runtime.getState().destination.place?.destinationId).toBe(site.destinationId)
    await vi.waitFor(() => expect(worldPort.enterDestination).toHaveBeenCalledWith(site.destinationId, 'interior'))
    runtime.dispatch({ type: 'destination.exited' })
    expect(runtime.getState().destination.place).toBeNull()
    await vi.waitFor(() => expect(worldPort.exitDestination).toHaveBeenCalledWith(site.destinationId))
    runtime.dispose()
  })

  it('wearFromWardrobe saves via gateway, updates outfit slice, bridges outfit.saved activity', async () => {
    const { runtime, raw } = makeRuntime()
    await runtime.wearFromWardrobe(look)
    expect(raw.identity.saveOutfit).toHaveBeenCalledWith(look)
    expect(runtime.getState().outfit.look?.id).toBe('worn')
    expect(runtime.world.activityHistory().some(a => a.activityId === 'outfit-saved')).toBe(true)
    runtime.dispose()
  })

  it('tryOnPiece previews without saving and bridges garment.tried', () => {
    const { runtime, raw } = makeRuntime()
    runtime.tryOnPiece(look.items[0])
    expect(runtime.getState().outfit.previewLook?.items).toHaveLength(1)
    expect(raw.identity.saveOutfit).not.toHaveBeenCalled()
    expect(runtime.world.activityHistory().some(a => a.activityId === 'garment-tried')).toBe(true)
    runtime.dispose()
  })

  it('interact routing: wardrobe target opens the wardrobe drawer (station.opened activity)', () => {
    const { runtime } = makeRuntime()
    runtime.interact('wardrobe')
    expect(runtime.getState().ui.drawer).toBe('wardrobe')
    expect(runtime.world.activityHistory().some(a => a.activityId === 'wardrobe-opened')).toBe(true)
    runtime.dispose()
  })

  it('world-object interactions delegate to the world runtime port', async () => {
    const { runtime, worldPort } = makeRuntime()
    const result = await runtime.interactWorldObject({ objectKey: 'lamp-1', kind: 'streetlight', action: 'toggle' })
    expect(result.changed).toBe(true)
    expect(worldPort.interact).toHaveBeenCalled()
    runtime.dispose()
  })
})

describe('consolidated service facades (WYA / VELARIS)', () => {
  it('wardrobe loads once and is shared; purchase invalidates the cache', async () => {
    const { runtime, raw } = makeRuntime()
    await runtime.services.wya.loadWardrobe()
    await runtime.services.wya.loadWardrobe()
    expect(raw.wardrobe.load).toHaveBeenCalledTimes(1)
    expect(runtime.getState().inventory.wardrobe).toHaveLength(1)
    await runtime.services.wya.buyClothing({ id: 'p1' } as never)
    expect(runtime.getState().inventory.wardrobeLoaded).toBe(false)
    expect(runtime.getState().inventory.ownedMall.p1).toBe(1)
    await runtime.services.wya.loadWardrobe()
    expect(raw.wardrobe.load).toHaveBeenCalledTimes(2)
    runtime.dispose()
  })

  it('velaris generateMesh bridges jewellery.created only on a real mesh', async () => {
    const { runtime } = makeRuntime()
    await runtime.services.velaris.generateMesh({ jewelry_type: 'ring', gemstone: 'ruby', metal: 'silver', carat: 1, shape: 'round' })
    expect(runtime.world.activityHistory().some(a => a.activityId === 'jewellery-created')).toBe(true)
    runtime.dispose()
  })
})
