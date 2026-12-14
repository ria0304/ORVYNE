import * as THREE from 'three'
import { writeFileSync } from 'node:fs'
import { describe, it } from 'vitest'
import { buildWorld } from './scene'

function trisOf(geo: THREE.BufferGeometry): number {
  const idx = geo.getIndex()
  if (idx) return idx.count / 3
  return (geo.getAttribute('position')?.count ?? 0) / 3
}

const fakeGradient = { addColorStop: () => undefined }
const fakeCtx = new Proxy({}, {
  get: (_t, prop) => () => {
    if (prop === 'measureText') return { width: 0 }
    if (prop === 'createLinearGradient' || prop === 'createRadialGradient') return fakeGradient
    return undefined
  },
  set: () => true,
})
;(globalThis as unknown as { document: unknown }).document = {
  createElement: () => ({ width: 0, height: 0, getContext: () => fakeCtx, toDataURL: () => '' }),
}

describe('perf count (temp)', () => {
  it('counts meshes/tris per top group', () => {
    const scene = new THREE.Scene()
    let layout: ReturnType<typeof buildWorld> | null = null
    try { layout = buildWorld(scene) } catch (e) { writeFileSync('/tmp/opencode/perfcount.txt', 'BUILD_ERROR ' + String(e) + '\n' + (e instanceof Error ? (e.stack ?? '') : '')) }
    if (!layout) return
    const rows: string[] = []
    let totalMesh = 0, totalTris = 0, casters = 0
    const geos = new Set<THREE.BufferGeometry>()
    scene.traverse(o => {
      if ((o as THREE.Mesh).isMesh) {
        const m = o as THREE.Mesh
        geos.add(m.geometry)
        totalMesh++
        totalTris += trisOf(m.geometry) * (m instanceof THREE.InstancedMesh ? (m as THREE.InstancedMesh).count : 1)
        if (m.castShadow) casters++
      }
    })
    rows.push(`TOTAL meshes=${totalMesh} tris~${Math.round(totalTris)} casters=${casters} distinctGeo=${geos.size}`)
    layout.cityRoot.traverse(o => { void o })
    for (const child of layout.cityRoot.children) {
      let meshes = 0, tris = 0, cast = 0
      child.traverse(o => {
        if ((o as THREE.Mesh).isMesh) {
          const m = o as THREE.Mesh
          meshes++
          tris += trisOf(m.geometry) * (m instanceof THREE.InstancedMesh ? (m as THREE.InstancedMesh).count : 1)
          if (m.castShadow) cast++
        }
      })
      rows.push(`${child.name || child.type} meshes=${meshes} tris~${Math.round(tris)} casters=${cast}`)
    }
    writeFileSync('/tmp/opencode/perfcount.txt', rows.join('\n'))
  })
})
