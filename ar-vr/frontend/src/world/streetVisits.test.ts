import { describe, expect, it, vi } from 'vitest'
import { createStreetVisits } from './streetVisits'

const services = () => ({
  interact: vi.fn(),
  enterDestination: vi.fn(async () => undefined),
  exitDestination: vi.fn(async () => undefined),
  sendProgression: vi.fn(async () => undefined),
})

describe('street visits', () => {
  it('records entering and leaving TryOn once each', async () => {
    const port = services()
    const visits = createStreetVisits(port)
    await visits.enter('tryon-studio')
    await visits.enter('tryon-studio')
    await visits.leave()
    await visits.leave()
    expect(port.enterDestination.mock.calls).toEqual([['tryon-studio', 'interior', 'commercial']])
    expect(port.exitDestination.mock.calls).toEqual([['tryon-studio']])
  })

  it('records entering and leaving the VELARIS atelier once each', async () => {
    const port = services()
    const visits = createStreetVisits(port)
    await visits.enter('velaris-atelier')
    await visits.enter('velaris-atelier')
    await visits.leave()
    await visits.leave()
    expect(port.enterDestination.mock.calls).toEqual([['velaris-atelier', 'interior', 'commercial']])
    expect(port.exitDestination.mock.calls).toEqual([['velaris-atelier']])
  })

  it('records the exit even if the panel closes while still entering', async () => {
    const port = services()
    const visits = createStreetVisits(port)
    await Promise.all([visits.enter('tryon-studio'), visits.leave()])
    expect(port.exitDestination).toHaveBeenCalledTimes(1)
  })

  it('records entering and leaving Artisan Plaza once each', async () => {
    const port = services()
    const visits = createStreetVisits(port)
    await visits.enter('artisan-plaza')
    await visits.enter('artisan-plaza')
    await visits.leave()
    await visits.leave()
    expect(port.enterDestination.mock.calls).toEqual([['artisan-plaza', 'interior', 'commercial']])
    expect(port.exitDestination.mock.calls).toEqual([['artisan-plaza']])
  })

  it('ignores venues outside the street family', async () => {
    const port = services()
    await createStreetVisits(port).enter('mall-tryon')
    expect(port.enterDestination).not.toHaveBeenCalled()
  })

  it('dispatches garment.tried only during an active TryOn street visit', async () => {
    const port = services()
    const visits = createStreetVisits(port)

    expect(visits.notifyGarmentTried({ itemId: 'idle' })).toBe(false)

    await visits.enter('velaris-atelier')
    expect(visits.notifyGarmentTried({ itemId: 'velaris' })).toBe(false)

    await visits.enter('tryon-studio')
    expect(visits.notifyGarmentTried({ itemId: 'dress-1', name: 'Dress' })).toBe(true)

    const tried = visits.runtime.activityHistory().filter(record => record.activityId === 'garment-tried')
    expect(tried).toHaveLength(1)
    expect(tried[0]).toMatchObject({ category: 'fitting', destinationId: 'tryon-studio' })
    expect(port.sendProgression).toHaveBeenCalledWith(expect.objectContaining({
      eventKind: 'tryon_generated',
      activityId: 'garment-tried',
    }))
  })
})
