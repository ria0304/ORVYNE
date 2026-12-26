import { describe, expect, it } from 'vitest'
import * as THREE from 'three'
import { createPerfGovernor, exposureFor, horizonColor, skyTuning, sunState } from './realism'

describe('realism helpers', () => {
  it('puts the sun overhead at noon, below the horizon at midnight and golden at dawn', () => {
    expect(sunState(0.5).elevation).toBeCloseTo(1)
    expect(sunState(0.5).daylight).toBe(1)
    expect(sunState(0).daylight).toBe(0)
    expect(sunState(0.5).golden).toBe(0)
    const dawn = sunState(0.27)
    expect(dawn.golden).toBeGreaterThan(0.6)
    expect(dawn.direction.length()).toBeCloseTo(1)
    expect(sunState(Number.NaN).elevation).toBeCloseTo(1)
  })

  it('exposes more at day than night and dims for weather', () => {
    expect(exposureFor(1, 'clear')).toBeGreaterThan(exposureFor(0, 'clear'))
    expect(exposureFor(1, 'rain')).toBeLessThan(exposureFor(1, 'clear'))
  })

  it('makes the sky hazier and whiter in bad weather', () => {
    expect(skyTuning('rain', 0).turbidity).toBeGreaterThan(skyTuning('clear', 0).turbidity)
    expect(skyTuning('clear', 1).rayleigh).toBeGreaterThan(skyTuning('clear', 0).rayleigh)
  })

  it('fades the horizon haze to near-black at night and grey in rain', () => {
    const night = horizonColor(0, 0, 'clear', new THREE.Color())
    const day = horizonColor(1, 0, 'clear', new THREE.Color())
    expect(day.getHex()).not.toBe(night.getHex())
    expect(night.r + night.g + night.b).toBeLessThan(0.1)
    const rain = horizonColor(1, 0, 'rain', new THREE.Color())
    expect(Math.abs(rain.r - rain.b)).toBeLessThan(Math.abs(day.r - day.b))
  })

  it('steps quality down on sustained slowness: reduce, then disable', () => {
    const gov = createPerfGovernor(1 / 24, 30)
    const verdicts: string[] = []
    for (let i = 0; i < 200; i++) verdicts.push(gov.sample(0.12))
    const firstReduce = verdicts.indexOf('reduce')
    const firstDisable = verdicts.indexOf('disable')
    expect(firstReduce).toBeGreaterThan(-1)
    expect(firstDisable).toBeGreaterThan(firstReduce)
  })

  it('never degrades on healthy frame times or on tab-switch spikes', () => {
    const gov = createPerfGovernor(1 / 24, 30)
    for (let i = 0; i < 300; i++) expect(gov.sample(i % 50 === 0 ? 2 : 1 / 60)).toBe('ok')
  })

  it('recovers quality after a sustained healthy run: restore, then recover', () => {
    // Small recover window so the test stays fast; degradation first.
    const gov = createPerfGovernor(1 / 24, 30, 1 / 55, 60)
    for (let i = 0; i < 200; i++) gov.sample(0.12)
    const verdicts: string[] = []
    for (let i = 0; i < 400; i++) verdicts.push(gov.sample(1 / 60))
    const restore = verdicts.indexOf('restore')
    const recover = verdicts.indexOf('recover')
    expect(restore).toBeGreaterThan(-1)
    expect(recover).toBeGreaterThan(restore)
    // Recovery is hysteretic: it needs a sustained healthy run, not one frame.
    expect(restore).toBeGreaterThanOrEqual(59)
  })

  it('does not emit recovery verdicts at full quality', () => {
    const gov = createPerfGovernor(1 / 24, 30, 1 / 55, 10)
    for (let i = 0; i < 400; i++) expect(gov.sample(1 / 60)).toBe('ok')
  })
})
