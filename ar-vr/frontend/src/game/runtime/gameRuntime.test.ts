import { describe, expect, it, vi } from 'vitest'
import { GameRuntime } from './gameRuntime'
import type { GameGateway } from './gameGateway'
import { createLaneWorldRuntime } from '../world/worldRuntimeBridge'
import { DESTINATION_SITES } from '../world/destinations'
import type { Look } from '../state/types'
import type { OwnedItem } from '../net/inventoryApi'
import type { AppearanceSpec } from '../net/appearanceApi'
import { allDestinationActivities, loadCompletions } from '../../lib/destinationActivities'
import { activityStationKey } from '../../lib/venues3d'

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
      loadAppearance: vi.fn(async (): Promise<AppearanceSpec> => ({
        user_id: 'u1',
        avatar: { display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null },
        items: [], slots: {}, saved: false,
      })),      saveAvatar: vi.fn(async () => ({ display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null })),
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
    inventory: {
      loadOwned: vi.fn(async (): Promise<OwnedItem[]> => []),
    },
    wardrobe: {
      load: vi.fn(async () => [{ item_id: 'w1', name: 'Knit' }]),      updateItem: vi.fn(async () => undefined),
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
    npcs: {
      list: vi.fn(async () => []),
      setEnabled: vi.fn(async () => ({})),
      interact: vi.fn(async () => ({ reply: 'Welcome in — mind the step.', name: 'Juno' })),
      forget: vi.fn(async () => ({})),
    },
    npcDepth: {
      personas: vi.fn(async () => ({
        personas: [
          { id: 'mara', name: 'Mara', archetype: 'socialiser', role: 'x', home_place: 'cafe', traits: {}, goal: {} },
          { id: 'ines', name: 'Ines', archetype: 'shopkeeper', role: 'x', home_place: 'boutique', traits: {}, goal: {} },
        ],
        count: 2,
      })),
      state: vi.fn(async (id: string) => ({
        npc_id: id, name: id, archetype: 'socialiser', role: 'x', traits: {}, goal: {},
        mood: 0.5, energy: 0.6, schedule: { activity: 'chat', place: 'cafe', segment_start: 0, next_change_hour: 24 },
        weather: 'clear', world_signals: {}, relationship: 'neutral', affinity: 0, interactions: 0,
        gifts: 0, shop_open: true, stock: 8, bags_carried: 0, seen_outfits: [], memories: [],
        npc_relationships: {}, outfit_hint: {}, llm_used: false,
      })),
      interact: vi.fn(async (id: string, body: Record<string, unknown> = {}) => ({
        npc_id: id, name: id, archetype: 'socialiser', role: 'x', traits: {}, goal: {},
        mood: 0.6, energy: 0.6, schedule: { activity: 'chat', place: 'cafe', segment_start: 0, next_change_hour: 24 },
        weather: 'clear', world_signals: {}, relationship: 'friend', affinity: 0.9, interactions: 1,
        gifts: 0, shop_open: true, stock: 8, bags_carried: 0, seen_outfits: [], memories: [],
        npc_relationships: {}, outfit_hint: {}, llm_used: false,
        dialogue: id === 'mara' ? 'Mara: Hey, friend — good to see you again.' : undefined,
      })),
    },
    lunaAutonomy: {
      context: vi.fn(async () => ({
        behaviour: { mode: 'follow', activity: 'on_foot', location: 'lane', reason: 'x', llm_used: false },
        speech: 'I will stay close.',
        world_signals: {}, clock: {}, llm_used: false,
      })),
    },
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
  it('hydrates from the canonical appearance spec and loads owned inventory', async () => {
    const { runtime, raw } = makeRuntime()
    raw.identity.loadAppearance.mockImplementationOnce(async (): Promise<AppearanceSpec> => ({
      user_id: 'u1',
      avatar: {
        display_name: 'Mira', saved: true, avatar_type: 'human',
        primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null,
      },
      items: [{ slot: 'top', source: 'wya', item_id: 'w1', name: 'Tee', category: 'top', metadata: {} }],
      slots: {},
      saved: true,
    }))
    await runtime.hydrate()
    expect(raw.identity.loadAvatar).not.toHaveBeenCalled()
    expect(raw.identity.loadOutfit).not.toHaveBeenCalled()
    expect(runtime.getState().avatar.name).toBe('Mira')
    expect(runtime.getState().outfit.look?.items.some(item => item.item_id === 'w1')).toBe(true)
    await vi.waitFor(() => expect(raw.inventory.loadOwned).toHaveBeenCalled())
    runtime.dispose()
  })

  it('falls back to separate avatar + outfit reads when appearance is unavailable', async () => {
    const { runtime, raw } = makeRuntime()
    raw.identity.loadAppearance.mockRejectedValueOnce(new Error('missing'))
    await runtime.hydrate()
    expect(raw.identity.loadAvatar).toHaveBeenCalled()
    expect(raw.identity.loadOutfit).toHaveBeenCalled()
    expect(runtime.getState().avatar.name).toBe('Rae')
    runtime.dispose()
  })

  it('forwards destination enter/exit to the world runtime + gateway port', async () => {
    const { runtime, worldPort } = makeRuntime()
    const site = DESTINATION_SITES[0]
    runtime.dispatch({
      type: 'destination.entered',
      place: { destinationId: site.destinationId, name: site.name, category: site.category, returnSpot: site.returnSpot },
    })
    expect(runtime.getState().destination.place?.destinationId).toBe(site.destinationId)
    await vi.waitFor(() => expect(worldPort.enterDestination).toHaveBeenCalledWith(site.destinationId, 'interior', 'cultural'))
    runtime.dispatch({ type: 'destination.exited' })
    expect(runtime.getState().destination.place).toBeNull()
    await vi.waitFor(() => expect(worldPort.exitDestination).toHaveBeenCalledWith(site.destinationId))
    runtime.dispose()
  })

  it('talks to venue inhabitants at the venue location, not the street fallback', async () => {
    const { runtime, raw } = makeRuntime()
    const site = DESTINATION_SITES[0]
    runtime.dispatch({
      type: 'destination.entered',
      place: { destinationId: site.destinationId, name: site.name, category: site.category, returnSpot: site.returnSpot },
    })
    runtime.dispatch({
      type: 'interaction.npcNearChanged',
      npc: { id: 'lumi', name: 'Lumi', line: 'The garden is quiet today.', activity: 'watering the herbs', x: 1, z: 2 },
    })
    runtime.talkToNpc()
    await vi.waitFor(() => expect(raw.progression.talkToNpc).toHaveBeenCalled())
    expect(raw.progression.talkToNpc).toHaveBeenCalledWith('lumi', expect.objectContaining({
      location_id: site.destinationId,
      location_label: site.name,
      scheduled_line: 'The garden is quiet today.',
      activity: 'watering the herbs',
    }))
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

  it('wearFromWardrobe dispatches the canonical server look after save', async () => {
    const { runtime, raw } = makeRuntime()
    raw.identity.loadAppearance.mockImplementation(async (): Promise<AppearanceSpec> => ({
      user_id: 'u1',
      avatar: { display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null },
      items: [{ slot: 'top', source: 'wya', item_id: 'srv-1', name: 'Server Top', category: 'top', metadata: {} }],
      slots: {},
      saved: true,
    }))
    await runtime.wearFromWardrobe(look)
    expect(runtime.getState().outfit.look?.items.some(item => item.item_id === 'srv-1')).toBe(true)
    runtime.dispose()
  })

  it('refreshAfterLunaAction reloads via canonical appearance, not legacy outfit', async () => {
    const { runtime, raw } = makeRuntime()
    raw.identity.loadAppearance.mockImplementation(async (): Promise<AppearanceSpec> => ({
      user_id: 'u1',
      avatar: { display_name: 'Rae', saved: true, avatar_type: 'human', primary_color: '#6c5ce7', secondary_color: '#a29bfe', model_spec: null },
      items: [{ slot: 'top', source: 'wya', item_id: 'luna-1', name: 'Luna Top', category: 'top', metadata: {} }],
      slots: {},
      saved: true,
    }))
    await runtime.refreshAfterLunaAction()
    expect(raw.identity.loadAppearance).toHaveBeenCalled()
    expect(raw.identity.loadOutfit).not.toHaveBeenCalled()
    expect(runtime.getState().outfit.look?.items.some(item => item.item_id === 'luna-1')).toBe(true)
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

  it('completing an activity records it on the world server and refreshes progression', async () => {
    const { runtime, raw } = makeRuntime()
    const activity = allDestinationActivities()[0]
    runtime.beginDestinationActivity(activity)
    const result = runtime.performDestinationAction(activity.id, 'hit')
    expect(result?.status).toBe('completed')
    await vi.waitFor(() => expect(raw.world.completeActivity).toHaveBeenCalledWith(activity.destinationId, activity.id))
    await vi.waitFor(() => expect(raw.progression.loadState).toHaveBeenCalled())
    runtime.dispose()
  })

  it('cancels an in-progress destination activity when leaving or changing destination', () => {
    const { runtime } = makeRuntime()
    const activity = allDestinationActivities().find(entry => entry.mechanic === 'explore')!
    runtime.beginDestinationActivity(activity)
    expect(runtime.hasActiveActivity()).toBe(true)
    runtime.dispatch({ type: 'destination.exited' })
    expect(runtime.getState().activities[activity.id]?.status).toBe('cancelled')
    expect(runtime.hasActiveActivity()).toBe(false)
    runtime.beginDestinationActivity(activity)
    runtime.dispatch({
      type: 'destination.entered',
      place: { destinationId: activity.destinationId, name: 'Venue', category: 'atelier', returnSpot: { x: 0, z: 0, yaw: 0 } },
    })
    expect(runtime.getState().activities[activity.id]?.status).toBe('cancelled')
    expect(runtime.hasActiveActivity()).toBe(false)
    runtime.dispose()
  })

  it('a completed activity is not re-synced on repeat actions', async () => {
    const { runtime, raw } = makeRuntime()
    const activity = allDestinationActivities()[0]
    runtime.beginDestinationActivity(activity)
    runtime.performDestinationAction(activity.id, 'hit')
    await vi.waitFor(() => expect(raw.world.completeActivity).toHaveBeenCalledTimes(1))
    // Acting again on a completed state is a no-op.
    runtime.performDestinationAction(activity.id, 'hit')
    expect(raw.world.completeActivity).toHaveBeenCalledTimes(1)
    runtime.dispose()
  })

  it('starts and completes an activity from its venue station through the store', async () => {
    const { runtime, raw } = makeRuntime()
    const activity = allDestinationActivities().find(entry => entry.mechanic === 'explore')!
    const station = {
      destinationId: activity.destinationId,
      key: activityStationKey(activity.id),
      kind: 'activity',
      label: activity.label,
    }
    runtime.handleVenueInteract(station)
    expect(runtime.getState().activities[activity.id]?.status).toBe('active')
    expect(runtime.hasActiveActivity()).toBe(true)
    for (let step = 0; step < activity.goal; step += 1) {
      runtime.handleVenueInteract(station)
    }
    expect(runtime.getState().activities[activity.id]?.status).toBe('completed')
    expect(runtime.hasActiveActivity()).toBe(false)
    await vi.waitFor(() => expect(raw.world.completeActivity).toHaveBeenCalledWith(activity.destinationId, activity.id))
    runtime.dispose()
  })

  it('restores server completion records through the world gateway', async () => {
    const { runtime, raw } = makeRuntime()
    const activity = allDestinationActivities()[0]
    const stored = new Map<string, string>()
    const storage = {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => { stored.set(key, value) },
    }
    vi.stubGlobal('window', { localStorage: storage })
    raw.world.loadActivityCompletions.mockResolvedValueOnce([
      { destination_id: activity.destinationId, activity_id: activity.id, completed_at: '2026-01-01T00:00:00Z' },
    ])
    await runtime.hydrate()
    await vi.waitFor(() => expect(raw.world.loadActivityCompletions).toHaveBeenCalled())
    await vi.waitFor(() => expect(loadCompletions(storage)[activity.destinationId]).toContain(activity.id))
    vi.unstubAllGlobals()
    runtime.dispose()
  })

  it('arcade marker sweeps on wall-clock time with a real gold-zone window', () => {
    const { runtime } = makeRuntime()
    // 15 s triangle wave: 0 at t=0, peak at 7.5 s, back to 0 at 15 s.
    expect(runtime.arcadePhaseAt(0)).toBe(0)
    expect(runtime.arcadePhaseAt(7500)).toBe(1)
    expect(runtime.arcadePhaseAt(15000)).toBe(0)
    // Gold zone is the peak window 0.4–0.6 only — early/late presses miss.
    expect(runtime.arcadeZoneIsHit(2999)).toBe(false)
    expect(runtime.arcadeZoneIsHit(3750)).toBe(true)
    expect(runtime.arcadeZoneIsHit(4500)).toBe(true)
    expect(runtime.arcadeZoneIsHit(7500)).toBe(false)
    expect(runtime.arcadeZoneIsHit(11250)).toBe(true)
    runtime.dispose()
  })

  it('garden plants need watering before they grow, and harvesting resets them', () => {
    const { runtime } = makeRuntime()
    runtime.interact('botanical-gardens')
    // Freshly planted seeds are dry: no harvest is available yet.
    expect(runtime.gardenActionIsHit()).toBe(false)
    const t0 = 1_000_000
    expect(runtime.gardenAct(t0)).toBe('watered')
    // Watered seed grows after 4 s; still not ready.
    runtime.tickGarden(t0 + 4001)
    expect(runtime.gardenActionIsHit()).toBe(false)
    // Water the growing plant, wait, and it becomes ready to harvest.
    expect(runtime.gardenAct(t0 + 4001)).toBe('watered')
    runtime.tickGarden(t0 + 8002)
    expect(runtime.gardenActionIsHit()).toBe(true)
    expect(runtime.gardenAct(t0 + 8002)).toBe('harvested')
    // The harvested plant is a dry seed again; nothing else is ready.
    expect(runtime.gardenActionIsHit()).toBe(false)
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

describe('fashion ownership loop (buy → one wardrobe → wear)', () => {
  it('mall purchase lands in the central wardrobe and wears onto the avatar identity', async () => {
    const { runtime, raw } = makeRuntime()
    const owned = new Set<string>()
    const piece = { item_id: 'mall:knit-1', name: 'Camel knit', category: 'top', color: '#C68B59' }
    const product = {
      id: 'mall:knit-1', storeId: 'mall-boutique', name: 'Camel knit', price: 10, stock: 2,
      description: '', category: 'clothing', subcategory: 'top', image: '', destination: 'tryon',
      previewType: '', colors: ['#C68B59'], sizes: ['M'],
    }
    raw.mall.buyClothing.mockImplementation(async () => { owned.add('mall:knit-1'); return { replayed: false } })
    raw.wardrobe.load.mockImplementation(async () => (owned.has('mall:knit-1') ? [piece] : []))

    await runtime.services.wya.loadWardrobe()
    expect(runtime.getState().inventory.wardrobe).toHaveLength(0)

    await runtime.services.wya.buyClothing(product as never)
    expect(runtime.getState().inventory.ownedMall['mall:knit-1']).toBe(1)
    expect(runtime.getState().inventory.wardrobeLoaded).toBe(false)

    await runtime.services.wya.loadWardrobe()
    expect(runtime.getState().inventory.wardrobe.map(i => i.item_id)).toEqual(['mall:knit-1'])

    await runtime.wearFromWardrobe({
      id: 'worn', name: 'Worn look', note: '',
      items: [{ slot: 'top', category: 'top', item_id: 'mall:knit-1', name: 'Camel knit', color: '#C68B59', source: 'wya' }],
    })
    expect(runtime.getState().outfit.look?.items[0]?.item_id).toBe('mall:knit-1')
    expect(raw.identity.saveOutfit).toHaveBeenCalled()
    runtime.dispose()
  })

  it('VELARIS purchase → wardrobe → try-on preview → wear keeps jewellery provenance', async () => {
    const { runtime, raw } = makeRuntime()
    const owned = new Set<string>()
    raw.velaris.buyPiece.mockImplementation(async () => { owned.add('velaris-ring-1'); return { replayed: false } })
    raw.wardrobe.load.mockImplementation(async () =>
      owned.has('velaris-ring-1')
        ? [{ item_id: 'velaris-ring-1', name: 'Ruby ring', category: 'ring', color: '#9e1b32', slot: 'ring', metal: 'silver' }]
        : [])

    await runtime.services.velaris.buyPiece('velaris-ring-1')
    expect(runtime.getState().inventory.ownedMall['velaris-ring-1']).toBe(1)

    await runtime.services.wya.loadWardrobe()
    expect(runtime.getState().inventory.wardrobe[0]?.item_id).toBe('velaris-ring-1')

    runtime.tryOnPiece({
      slot: 'ring', category: 'ring', item_id: 'velaris-ring-1', name: 'Ruby ring',
      color: '#9e1b32', source: 'velaris', metadata: { mall_product_id: 'velaris-ring-1' },
    })
    await runtime.wearPreview()
    const saved = (raw.identity.saveOutfit.mock.calls.at(-1) as unknown[])[0] as Look
    expect(saved.items.some(item => item.item_id === 'velaris-ring-1' && item.source === 'velaris')).toBe(true)
    expect(runtime.getState().outfit.look?.items.some(item => item.slot === 'ring')).toBe(true)
    runtime.dispose()
  })
  it('loads the unified ownership record into the inventory slice', async () => {
    const { runtime, raw } = makeRuntime()
    raw.inventory.loadOwned.mockImplementationOnce(async () => [
      { id: 1, item_id: 'mall:knit-1', kind: 'garment', source: 'mall', name: 'Knit', quantity: 1, appearance: {}, details: {}, transaction_id: 't1', acquired_at: null },
    ])
    await runtime.services.inventory.loadOwned()
    expect(runtime.services.inventory.owns('mall:knit-1')).toBe(true)
    expect(runtime.getState().inventory.ownedItems).toHaveLength(1)
    runtime.dispose()
  })
})

describe('NPC depth integration (A3)', () => {
  it('syncNpcDepth loads server npc-depth states into the store', async () => {
    const { runtime } = makeRuntime()
    await runtime.syncNpcDepth()
    expect(runtime.getState().npcDepth['mara']).toMatchObject({ npc_id: 'mara' })
    expect(runtime.getState().npcDepth['ines']).toBeTruthy()
    runtime.dispose()
  })

  it('talkToNpc records a depth interaction and prefers the depth dialogue', async () => {
    const { runtime, raw } = makeRuntime()
    runtime.dispatch({
      type: 'interaction.npcNearChanged',
      npc: { id: 'mara', name: 'Mara', line: 'scheduled', activity: '', x: 1, z: 2, source: 'lane' },
    })
    runtime.talkToNpc()
    await vi.waitFor(() => expect((raw as unknown as { npcDepth: { interact: ReturnType<typeof vi.fn> } }).npcDepth.interact)
      .toHaveBeenCalledWith('mara', expect.objectContaining({ kind: 'chat', gift: false })))
    await vi.waitFor(() => expect(runtime.getState().companion.lunaLine).toContain('Hey, friend'))
    const depthInteract = (raw as unknown as { npcDepth: { interact: ReturnType<typeof vi.fn> } }).npcDepth.interact
    expect(depthInteract.mock.calls.filter(([id]) => id === 'mara')).toHaveLength(1)
    expect(depthInteract).not.toHaveBeenCalledWith('mara', expect.objectContaining({ gift: true }))
    runtime.dispose()
  })

  it('Luna autonomy context is exposed through the gateway', async () => {
    const { runtime } = makeRuntime()
    const res = await runtime.gateway.lunaAutonomy.context({ activity: 'driving', location: 'lane' })
    expect(res.behaviour.mode).toBe('follow')
    expect(res.speech).toBe('I will stay close.')
    runtime.dispose()
  })
})

describe('Luna proactive speech guard', () => {
  it('does not overwrite a fresh explicit Luna line, but speaks after the grace window', () => {
    const { runtime } = makeRuntime()
    let now = 5_000_000
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      runtime.dispatch({ type: 'luna.spoke', text: 'You found the garden chest!' })
      expect(runtime.speakProactiveLuna("We're at lane on day 0.")).toBe(false)
      expect(runtime.getState().companion.lunaLine).toBe('You found the garden chest!')
      now += 8001
      expect(runtime.speakProactiveLuna("We're at lane on day 0.")).toBe(true)
      expect(runtime.getState().companion.lunaLine).toBe("We're at lane on day 0.")
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })
})

describe('photo capture integration', () => {
  it('capturing a photo completes an active photography activity at that destination', async () => {
    const { runtime, raw } = makeRuntime()
    const canvas = { width: 320, height: 180 }
    const ctx = {
      filter: '', strokeStyle: '', lineWidth: 0, font: '',
      drawImage: vi.fn(), strokeRect: vi.fn(), fillText: vi.fn(),
    }
    const output = {
      width: 0, height: 0,
      getContext: () => ctx,
      toDataURL: () => 'data:image/png;base64,photo',
    }
    vi.stubGlobal('document', {
      querySelector: () => canvas,
      createElement: () => output,
    })
    try {
      const site = DESTINATION_SITES.find(entry => entry.destinationId === 'orvyne-beach')!
      runtime.dispatch({
        type: 'destination.entered',
        place: { destinationId: site.destinationId, name: site.name, category: site.category, returnSpot: site.returnSpot },
      })
      const activity = allDestinationActivities().find(entry => entry.id === 'orvyne-beach:photograph-the-sunset')!
      runtime.beginDestinationActivity(activity)
      await runtime.capturePhoto()
      expect(runtime.getState().activities[activity.id]?.status).toBe('completed')
      expect(raw.captures.save).toHaveBeenCalled()
      await vi.waitFor(() => expect(raw.world.completeActivity)
        .toHaveBeenCalledWith('orvyne-beach', activity.id))
    } finally {
      vi.unstubAllGlobals()
      runtime.dispose()
    }
  })
})

describe('social activity integration', () => {
  it('talking to a person advances and completes an active social activity', async () => {
    const { runtime, raw } = makeRuntime()
    const site = DESTINATION_SITES.find(entry => entry.destinationId === 'art-galleries')!
    runtime.dispatch({
      type: 'destination.entered',
      place: { destinationId: site.destinationId, name: site.name, category: site.category, returnSpot: site.returnSpot },
    })
    const activity = allDestinationActivities().find(entry => entry.destinationId === 'art-galleries' && entry.mechanic === 'social')!
    runtime.dispatch({
      type: 'interaction.npcNearChanged',
      npc: { id: 'mara', name: 'Mara', line: 'hello', activity: '', x: 1, z: 2, source: 'lane' },
    })
    runtime.beginDestinationActivity(activity)
    runtime.talkToNpc()
    await vi.waitFor(() => expect(runtime.getState().activities[activity.id]?.progress).toBe(1))
    runtime.talkToNpc()
    await vi.waitFor(() => expect(runtime.getState().activities[activity.id]?.status).toBe('completed'))
    await vi.waitFor(() => expect(raw.world.completeActivity).toHaveBeenCalledWith('art-galleries', activity.id))
    runtime.dispose()
  })
})

describe('bespoke destination activity mechanics', () => {
  const byId = (id: string) => allDestinationActivities().find(a => a.id === id)!

  it('garden: water, grow, water again, then harvest — in that order', () => {
    const { runtime } = makeRuntime()
    let now = 1_000_000
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const activity = byId('botanical-gardens:walk-the-glasshouse')
      runtime.beginDestinationActivity(activity)
      expect(runtime.gardenActionIsHit()).toBe(false)
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(1)
      now += 1000
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(2)
      runtime.tickGarden(now + 3001)
      now += 4000
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(3)
      runtime.tickGarden(now + 4002)
      expect(runtime.gardenActionIsHit()).toBe(true)
      now += 1000
      const done = runtime.actDestinationActivity(activity.id)
      expect(done?.status).toBe('completed')
      expect(done?.progress).toBe(activity.goal)
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })

  it('swim: steady ~1s stroke rhythm counts, rushing misses', () => {
    const { runtime } = makeRuntime()
    let now = 2_000_000
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const activity = byId('orvyne-beach:swim')
      runtime.beginDestinationActivity(activity)
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(1)
      now += 200
      const rushed = runtime.actDestinationActivity(activity.id)
      expect(rushed?.progress).toBe(1)
      expect(rushed?.attempts).toBe(2)
      now += 1000
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(2)
      now += 1000
      expect(runtime.actDestinationActivity(activity.id)?.status).toBe('completed')
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })

  it('climb: a new grip requires turning your view to a fresh hold', () => {
    const { runtime } = makeRuntime()
    let now = 3_000_000
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const activity = byId('sports-complex:climb-the-wall')
      runtime.beginDestinationActivity(activity)
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(1)
      now += 700
      const sameHold = runtime.actDestinationActivity(activity.id)
      expect(sameHold?.progress).toBe(1)
      runtime.dispatch({ type: 'player.moved', x: 0, z: 0, yaw: 1.2, pitch: 0 })
      now += 700
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(2)
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })

  it('wheel: boarding only counts in the platform window and completes in time', () => {
    const { runtime } = makeRuntime()
    let now = 208_000 // start of an 8 s gondola cycle
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const activity = byId('theme-parks:ride-the-wheel')
      runtime.beginDestinationActivity(activity)
      now = 211_600 // phase 0.45: gondola at the platform
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(1)
      now = 214_800 // phase 0.60: gondola has left, boarding misses
      const missed = runtime.actDestinationActivity(activity.id)
      expect(missed?.progress).toBe(1)
      expect(missed?.attempts).toBe(2)
      now = 219_600 // next gondola at the platform
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(2)
      now = 227_600
      const done = runtime.actDestinationActivity(activity.id)
      expect(done?.status).toBe('completed')
      expect(done?.progress).toBe(activity.goal)
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })

  it('cafe cook: each order step must be punched inside its window', () => {
    const { runtime } = makeRuntime()
    let now = 4_000_000
    const spy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const activity = byId('food-markets:cook-at-the-counter')
      runtime.beginDestinationActivity(activity)
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(1)
      now += 1500
      expect(runtime.actDestinationActivity(activity.id)?.progress).toBe(2)
      now += 1500
      expect(runtime.actDestinationActivity(activity.id)?.status).toBe('completed')
    } finally {
      spy.mockRestore()
      runtime.dispose()
    }
  })
})

describe('unified NPC conversation (lane + venue)', () => {
  it('venue inhabitants talk via the catalogue endpoint, lane neighbours via game talk', async () => {
    const { runtime, raw } = makeRuntime()
    const npcs = (raw as unknown as { npcs: { interact: ReturnType<typeof vi.fn> } }).npcs
    runtime.dispatch({
      type: 'interaction.npcNearChanged',
      npc: { id: 'juno', name: 'Juno', line: 'scheduled line', activity: 'shopkeeping', x: 1, z: 2, source: 'venue' },
    })
    runtime.talkToNpc()
    await vi.waitFor(() => expect(npcs.interact).toHaveBeenCalledWith('juno', expect.objectContaining({ lunaPresent: true })))
    await vi.waitFor(() => expect(runtime.getState().companion.lunaLine).toContain('mind the step'))
    expect(raw.progression.talkToNpc).not.toHaveBeenCalled()
    runtime.dispatch({ type: 'interaction.npcNearChanged', npc: null })
    runtime.dispose()
  })
})
