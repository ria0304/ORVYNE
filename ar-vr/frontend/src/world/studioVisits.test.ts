import { describe, expect, it, vi } from 'vitest'
import { DESTINATIONS } from '../lib/worldDestinations'
import { createStudioVisits, STUDIO_DESTINATIONS } from './studioVisits'

const services = () => ({
  interact: vi.fn(),
  enterDestination: vi.fn(async () => undefined),
  exitDestination: vi.fn(async () => undefined),
  sendProgression: vi.fn(async () => undefined),
})

describe('studio visits', () => {
  it('registers every Studio destination', () => {
    expect(STUDIO_DESTINATIONS.map(destination => destination.id).sort())
      .toEqual(DESTINATIONS.map(destination => destination.id).sort())
  })

  it('records entering and leaving a destination once each', async () => {
    const port = services()
    const visits = createStudioVisits(port)
    await visits.enter('orvyne-museum')
    await visits.enter('orvyne-museum')
    await visits.leave()
    await visits.leave()
    expect(port.enterDestination.mock.calls).toEqual([['orvyne-museum', 'interior', 'cultural']])
    expect(port.exitDestination.mock.calls).toEqual([['orvyne-museum']])
  })

  it('keeps a destination outside the catalogue from being invented', async () => {
    const port = services()
    await createStudioVisits(port).enter('not-a-studio-destination')
    expect(port.enterDestination).not.toHaveBeenCalled()
  })
})
