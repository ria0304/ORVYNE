import { describe, expect, it } from 'vitest'
import { captureViewpoint, normalizeCaptureName, normalizeCaptureSummary } from './captures'

describe('world captures', () => {
  it('normalizes untrusted capture summaries', () => {
    expect(normalizeCaptureSummary({
      capture_id: ' cap1 ', name: 'Living room', room_id: ' room-a ', byte_size: 2048,
      viewpoint: { mode: 'walk' }, image_url: '/api/captures/cap1/image', created_at: '2026-01-01',
    })).toEqual({
      capture_id: 'cap1', name: 'Living room', room_id: 'room-a', byte_size: 2048,
      viewpoint: { mode: 'walk' }, image_url: '/api/captures/cap1/image', created_at: '2026-01-01',
    })
    expect(normalizeCaptureSummary({ name: 'No id' })).toBeNull()
  })

  it('builds bounded viewpoints and trims names', () => {
    expect(captureViewpoint({
      mode: 'walk', perspective: 'first', roomId: ' room-a ', position: { x: 1.2345, y: 0, z: -2.9876 },
    })).toEqual({
      mode: 'walk', perspective: 'first', room_id: 'room-a', position: { x: 1.235, y: 0, z: -2.988 },
    })
    expect(normalizeCaptureName('   ', 'Fallback')).toBe('Fallback')
    expect(normalizeCaptureName('A'.repeat(200))).toHaveLength(120)
  })
})
