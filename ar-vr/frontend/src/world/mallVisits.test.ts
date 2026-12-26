import { describe, expect, it, vi } from 'vitest'
import { createMallVisits, MALL_DESTINATION_ID } from './mallVisits'

const services = () => ({
  interact: vi.fn(),
  enterDestination: vi.fn(async () => undefined),
  exitDestination: vi.fn(async () => undefined),
  sendProgression: vi.fn(async () => undefined),
})

describe('mall visits', () => {
  it('records entering and leaving the Galleria once each', async () => {
    const port = services()
    const visits = createMallVisits(port)
    await visits.enterMall()
    await visits.enterMall()
    await visits.leave()
    await visits.leave()
    expect(port.enterDestination.mock.calls).toEqual([[MALL_DESTINATION_ID, 'interior', 'commercial']])
    expect(port.exitDestination.mock.calls).toEqual([[MALL_DESTINATION_ID]])
  })

  it('ignores ids outside the mall family', async () => {
    const port = services()
    await createMallVisits(port).enter('tryon-studio')
    expect(port.enterDestination).not.toHaveBeenCalled()
  })
})
