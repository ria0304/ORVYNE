import * as THREE from 'three'

export interface NpcPresence {
  npc_id: string
  name: string
  role: string
  color: string
  room_id: string
  activity: string
  dialogue: string
  enabled: boolean
  target: [number, number, number]
}

export interface NpcLayer {
  group: THREE.Group
  update(dt: number, elapsed: number): void
  dispose(): void
}

function disposeTree(group: THREE.Group) {
  group.traverse(object => {
    const item = object as THREE.Mesh
    item.geometry?.dispose?.()
    const material = item.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(material)) material.forEach(value => value.dispose())
    else material?.dispose?.()
  })
}

export function createNpcLayer(presences: NpcPresence[]): NpcLayer {
  const group = new THREE.Group()
  group.name = 'world-inhabitants'
  const entries: Array<{ presence: NpcPresence; mesh: THREE.Group; phase: number }> = []

  for (const presence of presences) {
    if (!presence.enabled) continue
    const color = new THREE.Color(presence.color || '#6fbf73')
    const outfit = new THREE.MeshStandardMaterial({ color, roughness: 0.75 })
    const skin = new THREE.MeshStandardMaterial({ color: 0xe7bb95, roughness: 0.9 })
    const npc = new THREE.Group()
    npc.name = `npc-${presence.npc_id}`
    npc.userData.npcId = presence.npc_id
    npc.position.set(...presence.target)
    npc.traverse(object => (object.userData.npcId = presence.npc_id))
    const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.40, 4, 10), outfit)
    torso.position.y = 0.95
    const head = new THREE.Mesh(new THREE.SphereGeometry(0.16, 14, 10), skin)
    head.position.y = 1.46
    npc.add(torso, head)
    for (const side of [-1, 1]) {
      const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.05, 0.36, 4, 8), skin)
      arm.position.set(side * 0.25, 1.0, 0)
      const leg = new THREE.Mesh(new THREE.CapsuleGeometry(0.07, 0.42, 4, 8), outfit)
      leg.position.set(side * 0.1, 0.38, 0)
      npc.add(arm, leg)
    }
    const badge = new THREE.Mesh(
      new THREE.SphereGeometry(0.05, 10, 8),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.4 }),
    )
    badge.position.set(0, 1.72, 0)
    npc.add(badge)
    group.add(npc)
    entries.push({ presence, mesh: npc, phase: Math.random() * Math.PI * 2 })
  }

  return {
    group,
    update(dt, elapsed) {
      for (const entry of entries) {
        const dx = entry.presence.target[0] - entry.mesh.position.x
        const dz = entry.presence.target[2] - entry.mesh.position.z
        const distance = Math.hypot(dx, dz)
        if (distance > 0.05) {
          const step = Math.min(distance, dt * 0.65)
          entry.mesh.position.x += (dx / distance) * step
          entry.mesh.position.z += (dz / distance) * step
          entry.mesh.rotation.y = Math.atan2(dx, dz)
          entry.mesh.position.y = entry.presence.target[1] + Math.abs(Math.sin(elapsed * 6 + entry.phase)) * 0.035
        } else {
          entry.mesh.position.set(...entry.presence.target)
          entry.mesh.position.y += Math.sin(elapsed * 1.6 + entry.phase) * 0.004
        }
      }
    },
    dispose: () => disposeTree(group),
  }
}
