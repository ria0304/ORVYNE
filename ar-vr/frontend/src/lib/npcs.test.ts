import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { createNpcLayer, type NpcPresence } from './npcs'

const presence = (npcId: string, color: string, target: [number, number, number] = [0, 0, -2]): NpcPresence => ({
  npc_id: npcId,
  name: npcId,
  role: 'guide',
  color,
  room_id: 'hall',
  activity: 'waiting',
  dialogue: 'Hello',
  enabled: true,
  target,
})

describe('createNpcLayer', () => {
  it('reconciles changes without replacing existing inhabitant meshes', () => {
    const layer = createNpcLayer([presence('npc-a', '#22c55e')])
    const first = layer.group.getObjectByName('npc-npc-a') as THREE.Group
    const start = first.position.clone()
    expect(first).toBeInstanceOf(THREE.Group)

    layer.updatePresences([presence('npc-a', '#ef4444'), presence('npc-b', '#3b82f6')])

    expect(layer.group.getObjectByName('npc-npc-a')).toBe(first)
    expect(first.position.equals(start)).toBe(true)
    expect(layer.group.getObjectByName('npc-npc-b')).toBeInstanceOf(THREE.Group)

    layer.updatePresences([])
    expect(layer.group.getObjectByName('npc-npc-a')).toBeUndefined()
    expect(layer.group.getObjectByName('npc-npc-b')).toBeUndefined()
  })

  it('keeps NPC targets out of solid walls', () => {
    const layer = createNpcLayer([presence('npc-wall', '#22c55e', [0, 0, 0])], [
      { ax: -1, az: 0, bx: 1, bz: 0, r: 0.1 },
    ])
    const npc = layer.group.getObjectByName('npc-npc-wall') as THREE.Group
    expect(npc.position.z).toBeCloseTo(0.35, 2)
  })
})
