import * as THREE from 'three'
import { describe, expect, it } from 'vitest'
import { createEnvironment, seasonTint, windDrift } from './environment'

describe('environment', () => {
  it('clamps wind drift to a bounded frame delta', () => {
    expect(windDrift(1, 0.05)).toBeCloseTo(0.6, 5)
    expect(windDrift(2, 1)).toBeCloseTo(1.2, 5)
    expect(windDrift(-1, 0.05)).toBe(0)
  })

  it('applies seasonal tint to the sky background', () => {
    const environment = createEnvironment()
    const background = new THREE.Color()
    environment.update(0.5, 'clear', 0.016, background, { season: 'spring' })
    const spring = background.clone()
    environment.update(0.5, 'clear', 0.016, background, { season: 'winter' })
    expect(background.equals(spring)).toBe(false)
    expect(seasonTint('autumn')).toBe(0xd99a6c)
    environment.dispose()
  })

  it('disposes directional light shadow maps', () => {
    const environment = createEnvironment()
    const sun = environment.group.children.find(
      child => (child as THREE.DirectionalLight).isDirectionalLight,
    ) as THREE.DirectionalLight
    const shadowMap = new THREE.WebGLRenderTarget(1, 1)
    let disposed = false
    shadowMap.dispose = () => { disposed = true }
    sun.shadow.map = shadowMap
    environment.dispose()
    expect(disposed).toBe(true)
  })

  it('blows rain sideways when wind is present', () => {
    const environment = createEnvironment()
    const rain = environment.group.children.find(child => child.name === 'rain') as THREE.LineSegments
    const attribute = rain.geometry.getAttribute('position') as THREE.BufferAttribute
    attribute.setX(0, 0)
    attribute.setX(1, 0)
    attribute.needsUpdate = true

    environment.update(0.5, 'rain', 0.05, new THREE.Color(), { wind: 1 })

    expect(attribute.getX(0)).toBeCloseTo(0.6, 5)
    // Both ends of the streak drift together, keeping it a vertical line.
    expect(attribute.getX(1)).toBeCloseTo(0.6, 5)
    environment.dispose()
  })

  it('lifts dawn out of midnight darkness (twilight, not just direct sun)', () => {
    const environment = createEnvironment()
    const midnight = new THREE.Color()
    const dawn = new THREE.Color()
    environment.update(0, 'clear', 0.016, midnight)
    environment.update(0.273, 'clear', 0.016, dawn)
    const lum = (c: THREE.Color) => c.r + c.g + c.b
    expect(lum(dawn)).toBeGreaterThan(lum(midnight) + 0.15)
    environment.dispose()
  })
})
