import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import batisseGeometry from './__fixtures__/batisse-door-geometry.json'
import { createDistrict, DISTRICT_VENUES } from './district'
import { createNpcLayer, planDoorwayPath, type NpcPresence } from './npcs'
import { deriveSpatialModel, detectPortalCrossing } from './portal'
import { createHomeFromGeometry, geometryWithExteriorExit } from './scene'

describe('unified home and district navigation', () => {
  it('creates an explicit exterior opening and plans venue and return paths through it', () => {
    const prepared = geometryWithExteriorExit(batisseGeometry)
    expect(prepared?.floors[0].openings.some((opening: { type: string }) => opening.type === 'exterior-exit')).toBe(true)
    const home = createHomeFromGeometry(batisseGeometry)
    expect(home).not.toBeNull()
    if (!home) return
    const exit = home.exteriorExit
    expect(exit?.walkable).toBe(true)
    expect(exit?.externalNodeId).toBe('district:entry')
    expect(exit?.fromRoomId).toBe('room-a')
    const outsideSide = exit!.externalSide!
    expect(detectPortalCrossing(
      { x: exit!.center.x + exit!.normal.x * outsideSide * 0.12, z: exit!.center.z + exit!.normal.z * outsideSide * 0.12 },
      home.portals, new Map([[exit!.id, -outsideSide * 0.12]]), 10,
    )?.enteredRoomId).toBe('district:entry')
    expect(detectPortalCrossing(
      { x: exit!.center.x - exit!.normal.x * outsideSide * 0.12, z: exit!.center.z - exit!.normal.z * outsideSide * 0.12 },
      home.portals, new Map([[exit!.id, outsideSide * 0.12]]), 20,
    )?.enteredRoomId).toBe('room-a')
    const modelBounds = new THREE.Box3().setFromObject(home.group)
    const district = createDistrict(modelBounds, home.colliders, exit)
    try {
      const venue = district.navigation.nodes.find(node => node.id === 'velaris-atelier')!
      const outward = planDoorwayPath(
        { x: 3, z: 2 }, new THREE.Vector3(venue.position.x, venue.position.y, venue.position.z),
        home.rooms, home.portals, 'room-a', 'velaris-atelier', {}, district.navigation,
      )
      expect(outward.length).toBeGreaterThan(6)
      expect(outward.some(point => Math.hypot(point.x - exit!.center.x, point.z - exit!.center.z) < 0.01)).toBe(true)
      expect(outward[outward.length - 1].x).toBeCloseTo(venue.position.x)
      expect(outward[outward.length - 1].z).toBeCloseTo(venue.position.z)

      const homeTarget = home.rooms.find(room => room.room_id === 'room-b')!
      const returning = planDoorwayPath(
        venue.position, new THREE.Vector3(homeTarget.center.x, homeTarget.elevation, homeTarget.center.z),
        home.rooms, home.portals, 'velaris-atelier', 'room-b', {}, district.navigation,
      )
      expect(returning.length).toBeGreaterThan(6)
      expect(returning.some(point => Math.hypot(point.x - exit!.center.x, point.z - exit!.center.z) < 0.01)).toBe(true)
      expect(planDoorwayPath(
        { x: 3, z: 2 }, new THREE.Vector3(venue.position.x, venue.position.y, venue.position.z),
        home.rooms, home.portals, 'room-a', 'velaris-atelier', { 'room-a': false }, district.navigation,
      )).toEqual([])
      const presence: NpcPresence = {
        npc_id: 'district-walker', name: 'Walker', role: 'guide', color: '#22c55e', room_id: 'room-a',
        activity: 'walking', dialogue: 'Hello', enabled: true, target: [0, 0, 0], destination_id: 'velaris-atelier',
      }
      const layer = createNpcLayer([presence], district.navigationColliders, home.rooms, home.portals, {}, district.navigation)
      try {
        const npc = layer.group.getObjectByName('npc-district-walker') as THREE.Group
        const prior = npc.position.clone()
        let maxStep = 0
        for (let frame = 0; frame < 1200 && layer.navigationState(presence.npc_id) !== 'idle'; frame++) {
          layer.update(0.1, frame / 10)
          maxStep = Math.max(maxStep, npc.position.distanceTo(prior))
          prior.copy(npc.position)
        }
        expect(layer.navigationState(presence.npc_id)).toBe('idle')
        expect(layer.currentRoomId(presence.npc_id)).toBe('velaris-atelier')
        expect(npc.position.distanceTo(new THREE.Vector3(venue.position.x, venue.position.y, venue.position.z))).toBeLessThan(0.2)
        expect(maxStep).toBeLessThan(0.1)

        const returningPresence = { ...presence, destination_id: undefined }
        layer.updatePresences([returningPresence], district.navigationColliders, home.rooms, home.portals, {}, district.navigation)
        for (let frame = 0; frame < 1200 && layer.navigationState(presence.npc_id) !== 'idle'; frame++) layer.update(0.1, frame / 10)
        expect(layer.currentRoomId(presence.npc_id)).toBe('room-a')
      } finally {
        layer.dispose()
      }
      expect(planDoorwayPath(
        { x: 3, z: 2 }, new THREE.Vector3(venue.position.x, venue.position.y, venue.position.z),
        home.rooms, home.portals.filter(portal => !portal.externalNodeId), 'room-a', 'velaris-atelier', {}, district.navigation,
      )).toEqual([])
    } finally {
      district.dispose()
      home.group.traverse(object => {
        const mesh = object as THREE.Mesh
        mesh.geometry?.dispose()
        if (Array.isArray(mesh.material)) mesh.material.forEach(material => material.dispose())
        else mesh.material?.dispose()
      })
    }
  })

  it('does not invent an exterior exit when geometry has no suitable exterior wall', () => {
    const geometry = { units: 'm', floors: [{ id: 'ground', rooms: [{ id: 'room', polygon: [[0, 0], [2, 0], [2, 2], [0, 2]] }], walls: [] }] }
    const home = createHomeFromGeometry(geometry)
    expect(home?.exteriorExit ?? null).toBeNull()
    expect(deriveSpatialModel({ units: 'px', floors: [] })).toBeNull()
    if (home) home.group.traverse(object => (object as THREE.Mesh).geometry?.dispose())
  })

  it('physically walks between the home and every validated venue entrance', () => {
    const home = createHomeFromGeometry(batisseGeometry)!
    const district = createDistrict(new THREE.Box3().setFromObject(home.group), home.colliders, home.exteriorExit)
    const presence: NpcPresence = {
      npc_id: 'all-venues-walker', name: 'Walker', role: 'guide', color: '#22c55e', room_id: 'room-a',
      activity: 'walking', dialogue: 'Hello', enabled: true, target: [0, 0, 0],
    }
    const layer = createNpcLayer([presence], district.navigationColliders, home.rooms, home.portals, {}, district.navigation)
    try {
      for (const venue of DISTRICT_VENUES) {
        const visit = { ...presence, destination_id: venue.id }
        layer.updatePresences([visit], district.navigationColliders, home.rooms, home.portals, {}, district.navigation)
        for (let frame = 0; frame < 3000 && layer.navigationState(presence.npc_id) !== 'idle'; frame++) layer.update(0.1, frame / 10)
        expect(layer.navigationState(presence.npc_id)).toBe('idle')
        expect(layer.currentRoomId(presence.npc_id)).toBe(venue.id)

        layer.updatePresences([presence], district.navigationColliders, home.rooms, home.portals, {}, district.navigation)
        for (let frame = 0; frame < 3000 && layer.navigationState(presence.npc_id) !== 'idle'; frame++) layer.update(0.1, frame / 10)
        expect(layer.navigationState(presence.npc_id)).toBe('idle')
        expect(layer.currentRoomId(presence.npc_id)).toBe('room-a')
      }
    } finally {
      layer.dispose()
      district.dispose()
      home.group.traverse(object => {
        const mesh = object as THREE.Mesh
        mesh.geometry?.dispose()
        if (Array.isArray(mesh.material)) mesh.material.forEach(material => material.dispose())
        else mesh.material?.dispose()
      })
    }
  })
})
