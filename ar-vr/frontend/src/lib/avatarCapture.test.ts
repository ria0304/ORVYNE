import { describe, expect, it } from 'vitest'
import { assessPhotoMetrics, metricsFromRgba } from './avatarCapture'

describe('avatarCapture quality gate', () => {
  it('accepts a sharp portrait full-body photo', () => {
    const report = assessPhotoMetrics({ width: 480, height: 1024, brightness: 170, blurVariance: 300 })
    expect(report.ok).toBe(true)
    expect(report.issues).toEqual([])
  })

  it('rejects small, non-portrait, dark, overexposed and blurry photos with actionable messages', () => {
    const codes = (metrics: Parameters<typeof assessPhotoMetrics>[0]) => assessPhotoMetrics(metrics).issues.map(i => i.code)
    expect(codes({ width: 200, height: 400, brightness: 170, blurVariance: 300 })).toContain('too_small')
    expect(codes({ width: 1024, height: 600, brightness: 170, blurVariance: 300 })).toContain('not_portrait')
    expect(codes({ width: 480, height: 1024, brightness: 10, blurVariance: 300 })).toContain('too_dark')
    expect(codes({ width: 480, height: 1024, brightness: 250, blurVariance: 300 })).toContain('too_bright')
    expect(codes({ width: 480, height: 1024, brightness: 170, blurVariance: 2 })).toContain('blurry')
    expect(codes({ width: 0, height: 0, brightness: 0, blurVariance: 0 })).toContain('unreadable')
  })

  it('computes brightness and Laplacian variance from RGBA pixels', () => {
    const width = 32
    const height = 64
    const flat = new Uint8ClampedArray(width * height * 4).fill(200)
    for (let i = 3; i < flat.length; i += 4) flat[i] = 255
    const flatMetrics = metricsFromRgba(flat, width, height)
    expect(flatMetrics.brightness).toBeCloseTo(200, 0)
    expect(flatMetrics.blurVariance).toBeLessThan(1)

    const checker = new Uint8ClampedArray(width * height * 4)
    for (let y = 0; y < height; y += 1) {
      for (let x = 0; x < width; x += 1) {
        const p = (y * width + x) * 4
        const v = (x + y) % 2 === 0 ? 30 : 220
        checker[p] = v; checker[p + 1] = v; checker[p + 2] = v; checker[p + 3] = 255
      }
    }
    const checkerMetrics = metricsFromRgba(checker, width, height)
    expect(checkerMetrics.blurVariance).toBeGreaterThan(1000)
  })
})
