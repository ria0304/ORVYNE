import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { decorateStorefront } from './storefront'

describe('storefronts', () => {
  it.each(['tryon-studio', 'velaris-atelier', 'artisan-plaza'])('%s stays on its facade', id => {
    const body = new THREE.Group()
    decorateStorefront(body, { id, label: id, accent: 0xffffff })
    const box = new THREE.Box3().setFromObject(body)
    expect(box.min.z).toBeGreaterThan(2.2) // never inside the shop
    expect(box.max.z).toBeLessThan(2.6) // never out on the path
    expect(Math.max(-box.min.x, box.max.x)).toBeLessThanOrEqual(2.7)
    // the doorway stays clear
    for (const item of body.children[0].children) {
      const part = new THREE.Box3().setFromObject(item)
      expect(part.min.x >= 0.65 || part.max.x <= -0.65).toBe(true)
    }
  })
})
