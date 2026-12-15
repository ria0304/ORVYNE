import { describe, expect, it } from 'vitest'
import {
  createInitialCentralState, reduceGameEvent, selectActiveMission, selectWallet,
} from './gameState'
import { gameEventToWorldEvent } from './gameEvents'
import type { GameState, Look } from '../state/types'

const look: Look = {
  id: 'worn', name: 'Worn', note: '',
  items: [{ slot: 'top', category: 'top', item_id: 'a', name: 'Top', color: '#111111' }],
}

const server = {
  success: true,
  player: { display_name: 'Rae', avatar_saved: true, style_level: 2, style_xp: 10, next_level_xp: 100, title: 'Newcomer', rank: 'Newcomer', rank_index: 0 },
  wallet: { credits: 42, currency: 'ORV', owned_count: 3 },
  missions: [],
  active_mission: null,
  unlocks: [],
} as unknown as GameState

describe('central game-state owner (reducer + slices)', () => {
  it('progression slice drives wallet + mission selectors', () => {
    const s0 = createInitialCentralState()
    expect(selectWallet(s0)).toBeNull()
    const s1 = reduceGameEvent(s0, { type: 'progression.loaded', state: server })
    expect(selectWallet(s1)?.credits).toBe(42)
    expect(selectActiveMission(s1)).toBeNull()
  })

  it('outfit.worn sets look/draft and bumps wardrobeVersion', () => {
    const s0 = createInitialCentralState()
    const s1 = reduceGameEvent(s0, { type: 'outfit.worn', look })
    expect(s1.outfit.look?.id).toBe('worn')
    expect(s1.outfit.draftLook?.id).toBe('worn')
    expect(s1.outfit.wardrobeVersion).toBe(1)
  })

  it('destination slice enters and exits cleanly', () => {
    const s0 = createInitialCentralState()
    const place = { destinationId: 'atelier', name: 'Atelier', category: 'atelier', returnSpot: { x: 1, z: 2, yaw: 0 } }
    const s1 = reduceGameEvent(s0, { type: 'destination.entered', place })
    expect(s1.destination.place?.destinationId).toBe('atelier')
    const s2 = reduceGameEvent(s1, { type: 'destination.exited' })
    expect(s2.destination.place).toBeNull()
  })

  it('inventory slices load independently; invalidation clears loaded flags', () => {
    const s0 = createInitialCentralState()
    const s1 = reduceGameEvent(s0, { type: 'inventory.wardrobeLoaded', items: [{ item_id: 'w1' } as never] })
    expect(s1.inventory.wardrobeLoaded).toBe(true)
    const s2 = reduceGameEvent(s1, { type: 'wardrobe.invalidated' })
    expect(s2.inventory.wardrobeLoaded).toBe(false)
    expect(s2.inventory.version).toBe(1)
    expect(s2.outfit.wardrobeVersion).toBe(1)
  })

  it('drawer.opened clears prior error; player/clock slices stream through', () => {
    let s = createInitialCentralState()
    s = reduceGameEvent(s, { type: 'ui.errorRaised', message: 'boom' })
    s = reduceGameEvent(s, { type: 'drawer.opened', drawer: 'wardrobe' })
    expect(s.ui.error).toBe('')
    expect(s.ui.drawer).toBe('wardrobe')
    s = reduceGameEvent(s, { type: 'player.moved', x: 1, z: 2, yaw: 0.5, pitch: 0.1 })
    expect(s.player).toMatchObject({ x: 1, z: 2, yaw: 0.5, pitch: 0.1 })
    s = reduceGameEvent(s, { type: 'vehicle.changed', vehicle: { driving: true, x: 3, z: 4, yaw: 1 } })
    expect(s.player.driving).toBe(true)
    expect(s.player.vehicle?.x).toBe(3)
  })
})

describe('typed game events → world events', () => {
  it('maps outfit/garment/station/home/luna events for the activity bridge', () => {
    expect(gameEventToWorldEvent({ type: 'outfit.worn', look })?.kind).toBe('outfit.saved')
    expect(gameEventToWorldEvent({ type: 'outfit.garmentTried', piece: look.items[0] })?.kind).toBe('garment.tried')
    expect(gameEventToWorldEvent({ type: 'drawer.opened', drawer: 'wardrobe' })?.kind).toBe('station.opened')
    expect(gameEventToWorldEvent({ type: 'drawer.opened', drawer: 'fitting' })).toBeNull()
    expect(gameEventToWorldEvent({ type: 'home.changed', build: { rooms: [{}, {}] } as never })?.kind).toBe('home.built')
    expect(gameEventToWorldEvent({ type: 'home.furniturePlaced', count: 2 })?.kind).toBe('furniture.placed')
    expect(gameEventToWorldEvent({ type: 'jewellery.created', jewelryType: 'ring' })?.kind).toBe('jewellery.created')
    expect(gameEventToWorldEvent({ type: 'luna.spoke', text: 'hi', source: 'chat' })?.kind).toBe('luna.chatted')
    expect(gameEventToWorldEvent({ type: 'luna.spoke', text: 'hi' })).toBeNull()
    // Destination transitions are published by WorldRuntime.enter/exit itself.
    expect(gameEventToWorldEvent({ type: 'destination.exited' })).toBeNull()
  })
})
