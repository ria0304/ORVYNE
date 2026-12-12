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
    expect(port.enterDestination.mock.calls).toEqual([['tryon-studio', 'interior']])
    expect(port.exitDestination.mock.calls).toEqual([['tryon-studio']])
  })

  it('records the exit even if the panel closes while still entering', async () => {
    const port = services()
    const visits = createStreetVisits(port)
    await Promise.all([visits.enter('tryon-studio'), visits.leave()])
    expect(port.exitDestination).toHaveBeenCalledTimes(1)
  })

  it('ignores venues that are not on the runtime yet', async () => {
    const port = services()
    await createStreetVisits(port).enter('velaris-atelier')
    expect(port.enterDestination).not.toHaveBeenCalled()
  })
})
