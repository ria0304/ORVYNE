import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { LaneNpcLayer, finalePlaceFor, finaleWindow, findGridDetour, isColdHour, lanePlaceTargets } from './laneNpcs'
import { LANE_NPCS, LANE_PLACES, segmentAt } from './npcSchedule'
import { buildNeighbourhood } from './neighbourhood'
import { buildDistrict } from './district'
import { buildStreetProps } from './props'
import type { WallCollider } from '../../lib/collision'

const step = (layer: LaneNpcLayer, hour: number, times: number) => {
  for (let i = 0; i < times; i++) layer.update(0.1, hour)
}

describe('LaneNpcLayer', () => {
  it('starts every neighbour at their scheduled morning place', () => {
    const layer = new LaneNpcLayer(10)
    const positions = layer.positions()
    expect(positions.length).toBeGreaterThanOrEqual(10)
    const ines = positions.find(p => p.id === 'ines')!
    // 10:00 is inside Ines's 09–18 Studio 12 segment.
    expect(ines.x).toBeCloseTo(LANE_PLACES.studio.x, 3)
    expect(ines.z).toBeCloseTo(LANE_PLACES.studio.z, 3)
    layer.dispose()
  })

  it('Pack 2: neighbours are dressed rigs, not bare figures', () => {
    const layer = new LaneNpcLayer(10)
    // Every walker's outfit group gained garment meshes from createAvatar.
    const walkers = (layer as unknown as { walkers: { presence: { mesh: THREE.Object3D } }[] }).walkers
    expect(walkers.length).toBeGreaterThan(0)
    for (const walker of walkers) {
      let outfitMeshes = 0
      walker.presence.mesh.traverse(obj => {
        if (obj.name === 'avatar-outfit') outfitMeshes = obj.children.length
      })
      expect(outfitMeshes, 'outfit pieces rendered').toBeGreaterThan(0)
    }
    layer.dispose()
  })

  it('walks neighbours toward their next scheduled place', () => {
    const layer = new LaneNpcLayer(10)
    const cafe = LANE_PLACES.cafe
    const before = layer.positions().find(p => p.id === 'ines')!
    const distBefore = Math.hypot(before.x - cafe.x, before.z - cafe.z)
    // 19:00 is Ines's café-tea segment; 20s of steps at 0.1s = 27m of walking.
    step(layer, 19, 200)
    const after = layer.positions().find(p => p.id === 'ines')!
    const distAfter = Math.hypot(after.x - cafe.x, after.z - cafe.z)
    expect(distAfter).toBeLessThan(distBefore)
    expect(distAfter).toBeLessThan(1)
    layer.dispose()
  })

  it('fans neighbours sharing a scheduled place onto distinct spots', () => {
    let sharedGroups = 0
    for (let hour = 0; hour < 24; hour++) {
      const targets = lanePlaceTargets(hour, 0)
      const byPlace = new Map<string, Array<{ id: string; x: number; z: number }>>()
      for (const npc of LANE_NPCS) {
        const place = segmentAt(npc, hour, 0).place
        const target = targets.get(npc.id)!
        const group = byPlace.get(place) ?? []
        group.push({ id: npc.id, x: target.x, z: target.z })
        byPlace.set(place, group)
      }
      for (const [place, group] of byPlace) {
        if (group.length < 2) continue
        sharedGroups += 1
        // First neighbour keeps the exact anchor; everyone else is distinct.
        expect(group[0].x, `${group[0].id} anchor x`).toBeCloseTo(LANE_PLACES[place as keyof typeof LANE_PLACES].x, 6)
        expect(group[0].z, `${group[0].id} anchor z`).toBeCloseTo(LANE_PLACES[place as keyof typeof LANE_PLACES].z, 6)
        for (let i = 1; i < group.length; i++) {
          for (let j = 0; j < i; j++) {
            expect(
              Math.hypot(group[i].x - group[j].x, group[i].z - group[j].z),
              `${group[i].id} vs ${group[j].id} at ${place} @${hour}`,
            ).toBeGreaterThan(0.2)
          }
        }
      }
    }
    expect(sharedGroups).toBeGreaterThan(0)
  })

  it('finds the nearest neighbour within talking range only', () => {
    const layer = new LaneNpcLayer(10)
    const near = layer.nearest(LANE_PLACES.studio.x, LANE_PLACES.studio.z, 3)
    expect(near?.npc.id).toBe('ines')
    expect(layer.nearest(40, 40, 3)).toBeNull()
    layer.dispose()
  })

  it('culls far neighbours on low-quality devices (LOD)', () => {
    const layer = new LaneNpcLayer(10)
    const walkers = (layer as unknown as { walkers: { presence: { mesh: THREE.Object3D } }[] }).walkers
    layer.update(0.1, 10, { x: 500, z: 500 }, 0, 'low')
    expect(walkers.every(walker => walker.presence.mesh.visible === false)).toBe(true)
    // Back in range they reappear and animate again.
    layer.update(0.1, 10, { x: LANE_PLACES.studio.x, z: LANE_PLACES.studio.z }, 0, 'high')
    expect(walkers.some(walker => walker.presence.mesh.visible)).toBe(true)
    layer.dispose()
  })

  it('Priority 5: Boutique keeper enters through the door, not the shopfront', () => {
    const layer = new LaneNpcLayer(10)
    // Start Petra on the street (10:00 she schedules the boutique) and walk
    // her through the morning: she must pass near the door x=-8 before
    // ending inside, so sample her path for a door-adjacent visit.
    const petra = (layer as unknown as {
      walkers: { npc: { id: string }; position: { x: number; z: number } }[]
    }).walkers.find(w => w.npc.id === 'petra')!
    petra.position.x = 4.6; petra.position.z = -6 // start her out on the street
    let viaDoor = false
    for (let i = 0; i < 200; i++) {
      layer.update(0.1, 10)
      if (Math.hypot(petra.position.x + 8.0, petra.position.z + 2) < 1.2) viaDoor = true
    }
    expect(viaDoor).toBe(true)
    expect(petra.position.x).toBeLessThan(-9)
    layer.dispose()
  })

  it('Priority 5: hears a relationship line when the bonded neighbour is near', () => {
    const layer = new LaneNpcLayer(10)
    const walkers = (layer as unknown as {
      walkers: { npc: { id: string }; position: { x: number; z: number } }[]
    }).walkers
    const ines = walkers.find(w => w.npc.id === 'ines')!
    const mara = walkers.find(w => w.npc.id === 'mara')!
    // Park both neighbours side by side mid-Lane, with the player there too.
    ines.position.x = 4.6; ines.position.z = -6
    mara.position.x = 5.2; mara.position.z = -6
    const bond = layer.heardBond('ines', 4.6, -6)
    expect(bond).toContain('Mara')
    layer.dispose()
  })

  it('Mara reaches the café counter with real city colliders (pack3 regression)', () => {    const colliders: WallCollider[] = []
    const scene = new THREE.Scene()
    buildNeighbourhood(scene, colliders)
    buildDistrict(scene, colliders, {
      roadMaterial: new THREE.MeshStandardMaterial(),
      litWindowMaterial: new THREE.MeshStandardMaterial(),
    })
    buildStreetProps(scene, colliders)
    // Spawn at midnight (Mara at westHome), then run the morning: she must
    // actually arrive at the café counter, not stall short of it.
    const layer = new LaneNpcLayer(0)
    const mara = (layer as unknown as { walkers: { npc: { id: string }; position: { x: number; z: number } }[] })
      .walkers.find(w => w.npc.id === 'mara')!
    let minDist = Infinity
    for (let i = 0; i < 900; i++) {
      layer.update(0.1, 8.4, { x: 0, z: 9 }, 0, 'high', 0, 'clear', false, colliders)
      minDist = Math.min(minDist, Math.hypot(mara.position.x - LANE_PLACES.cafe.x, mara.position.z - LANE_PLACES.cafe.z))
    }
    const finalDist = Math.hypot(mara.position.x - LANE_PLACES.cafe.x, mara.position.z - LANE_PLACES.cafe.z)
    expect(finalDist, `Mara ended at ${mara.position.x},${mara.position.z}; closest ${minDist}`).toBeLessThan(1.2)
    layer.dispose()
  })

  it('still approaches when the destination anchor sits inside a wall clearance', () => {
    // Reproduces the in-browser case: the café anchor is within the nav
    // clearance of a counter wall, so the grid goal cell is blocked. The
    // neighbour must approach as close as geometry allows instead of
    // freezing while the ring fallback oscillates in place.
    const colliders: WallCollider[] = []
    const scene = new THREE.Scene()
    buildNeighbourhood(scene, colliders)
    buildDistrict(scene, colliders, {
      roadMaterial: new THREE.MeshStandardMaterial(),
      litWindowMaterial: new THREE.MeshStandardMaterial(),
    })
    buildStreetProps(scene, colliders)
    colliders.push({ ax: 7.35, az: -13, bx: 7.35, bz: -11, r: 0.25 })
    const layer = new LaneNpcLayer(0)
    const mara = (layer as unknown as { walkers: { npc: { id: string }; position: { x: number; z: number } }[] })
      .walkers.find(w => w.npc.id === 'mara')!
    for (let i = 0; i < 900; i++) {
      layer.update(0.1, 8.4, { x: 0, z: 9 }, 0, 'high', 0, 'clear', false, colliders)
    }
    const finalDist = Math.hypot(mara.position.x - LANE_PLACES.cafe.x, mara.position.z - LANE_PLACES.cafe.z)
    expect(finalDist, `Mara ended at ${mara.position.x},${mara.position.z}`).toBeLessThan(2.5)
    layer.dispose()
  })

  it('reports an activity for a known neighbour and none for a stranger', () => {
    const layer = new LaneNpcLayer(10)
    expect(layer.activityOf('ines', 10)).toContain('Studio 12')
    expect(layer.activityOf('nobody', 10)).toBe('')
    layer.dispose()
  })
})

interface WalkerView {
  npc: { id: string; name: string }
  position: THREE.Vector3
  umbrella: { visible: boolean }
  coat: { visible: boolean }
}

describe('weather-living neighbours (R2 D8)', () => {
  const walkersOf = (layer: LaneNpcLayer) =>
    (layer as unknown as { walkers: WalkerView[] }).walkers

  it('cold hours are deep night or winter days', () => {
    expect(isColdHour(2, 0)).toBe(true)
    expect(isColdHour(23.5, 0)).toBe(true)
    expect(isColdHour(10, 0)).toBe(false)
    expect(isColdHour(10, 90)).toBe(true) // winter season (days 84–111)
  })

  it('umbrellas rise only outdoors in rain; coats only in the cold', () => {
    const layer = new LaneNpcLayer(10)
    layer.update(0.1, 10, { x: 0, z: 0 }, 0, 'medium', 0, 'rain', false)
    const sheltered = new Set(['boutique', 'cafeTables', 'studio'])
    let anyUmbrella = false
    for (const walker of walkersOf(layer)) {
      const placeId = segmentAt(walker.npc as never, 10, 0).place
      if (walker.umbrella.visible) {
        anyUmbrella = true
        expect(sheltered.has(placeId), `${walker.npc.id} umbrella at sheltered ${placeId}`).toBe(false)
      }
      expect(walker.coat.visible).toBe(false) // 10:00 spring morning is not cold
    }
    expect(anyUmbrella).toBe(true)
    layer.dispose()

    const coldLayer = new LaneNpcLayer(2)
    coldLayer.update(0.1, 2, { x: 0, z: 0 }, 0, 'medium', 0, 'clear', false)
    for (const walker of walkersOf(coldLayer)) expect(walker.coat.visible).toBe(true)
    coldLayer.dispose()
  })

  it('comments on the player coat once, then cools down', () => {
    const layer = new LaneNpcLayer(10)
    const seen: string[] = []
    const seenNames: string[] = []
    layer.onWeatherComment = (name, line) => { seenNames.push(name); seen.push(line) }
    const walker = walkersOf(layer)[0]
    const near = { x: walker.position.x + 1, z: walker.position.z }
    layer.update(0.1, 10, near, 0, 'medium', 0, 'rain', true)
    expect(seen).toContain('Good coat for this weather — the Lane approves.')
    layer.update(0.1, 10, near, 0, 'medium', 0, 'rain', true)
    // The cooldown is per neighbour: other walkers may chime in, this one won't repeat.
    expect(seenNames.filter(name => name === walker.npc.name)).toHaveLength(1)
    layer.dispose()

    const soaked = new LaneNpcLayer(10)
    const lines: string[] = []
    soaked.onWeatherComment = (_name, line) => { lines.push(line) }
    const w2 = walkersOf(soaked)[0]
    soaked.update(0.1, 10, { x: w2.position.x + 1, z: w2.position.z }, 0, 'medium', 0, 'rain', false)
    expect(lines[0]).toContain('catch cold')
    soaked.dispose()
  })

  it('finale window gathers neighbours at the Studio 12 plaza (R2 D6)', () => {
    expect(finaleWindow(110)).toBe(true) // winter day 26 of 28
    expect(finaleWindow(100)).toBe(false) // winter day 16
    expect(finaleWindow(26)).toBe(false) // spring day 26
    const layer = new LaneNpcLayer(10)
    for (let i = 0; i < 300; i++) layer.update(0.1, 10, { x: 500, z: 500 }, 0, 'high', 110, 'clear', false)
    const near = layer.positions().filter(p => Math.hypot(p.x - 1.9, p.z + 22.3) < 4.5)
    expect(near.length).toBeGreaterThanOrEqual(5)
    const spot = finalePlaceFor('ines')
    expect(spot.label).toContain('Fashion Week')
    layer.dispose()
  })

  it('sheltering: an outdoor neighbour drifts to an awning in the rain', () => {
    const layer = new LaneNpcLayer(10)
    const anchorsAll = [{ x: -8, z: -2 }, { x: 8.2, z: -12 }, { x: 1.9, z: -24 }, { x: 0, z: 0.8 }]
    const walker = walkersOf(layer).find(w => {
      const p = segmentAt(w.npc as never, 10, 0).place
      if (['boutique', 'cafeTables', 'studio'].includes(p)) return false
      const place = LANE_PLACES[p]
      return anchorsAll.some(a => Math.hypot(a.x - place.x, a.z - place.z) < 7)
    })!
    expect(walker).toBeTruthy()
    // Stand the walker at her scheduled outdoor place, then rain on her.
    const place = LANE_PLACES[segmentAt(walker.npc as never, 10, 0).place]
    walker.position.set(place.x, 0, place.z)
    const anchors = [{ x: -8, z: -2 }, { x: 8.2, z: -12 }, { x: 1.9, z: -24 }, { x: 0, z: 0.8 }]
    const nearest = (x: number, z: number) => Math.min(...anchors.map(a => Math.hypot(a.x - x, a.z - z)))
    const before = nearest(walker.position.x, walker.position.z)
    for (let i = 0; i < 40; i++) layer.update(0.1, 10, { x: 500, z: 500 }, 0, 'high', 0, 'rain', false)
    const after = nearest(walker.position.x, walker.position.z)
    expect(after).toBeLessThan(before)
    // In clear weather she simply stays at her place.
    layer.dispose()
  })

  it('grid detour routes around a wall between two street points', () => {
    const wall = [{ ax: 0, az: -3, bx: 0, bz: 3, r: 0.16 }]
    const path = findGridDetour({ x: -5, z: 0 }, { x: 5, z: 0 }, wall)
    expect(path).toBeTruthy()
    // The route must swing around a wall end (|z| beyond the wall span).
    expect(Math.max(...(path ?? []).map(p => Math.abs(p.z)))).toBeGreaterThan(3.2)
    // Every consecutive leg keeps clear of the wall segment.
    const segDist = (px: number, pz: number) => Math.hypot(px - 0, pz - Math.max(-3, Math.min(3, pz)))
    const chain = [{ x: -5, z: 0 }, ...(path ?? []), { x: 5, z: 0 }]
    for (let i = 1; i < chain.length; i++) {
      const a = chain[i - 1], b = chain[i]
      const steps = 24
      for (let s = 0; s <= steps; s++) {
        const x = a.x + (b.x - a.x) * (s / steps)
        const z = a.z + (b.z - a.z) * (s / steps)
        expect(segDist(x, z)).toBeGreaterThan(0.4)
      }
    }
  })
})
