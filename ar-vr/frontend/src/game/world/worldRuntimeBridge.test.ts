import { describe, expect, it, vi } from 'vitest'
import { createLaneWorldRuntime, laneDestinationRegistry } from './worldRuntimeBridge'
import { DESTINATION_SITES } from './destinations'
import type { WorldServicePort } from '../../world/worldRuntime'

const fakeServices = (): WorldServicePort & {
  entered: string[]
  exited: string[]
} => {
  const entered: string[] = []
  const exited: string[] = []
  return {
    entered,
    exited,
    interact: vi.fn(async () => ({ state: {}, message: 'ok', changed: true })),
    enterDestination: vi.fn(async id => { entered.push(id) }),
    exitDestination: vi.fn(async id => { exited.push(id) }),
    sendProgression: vi.fn(async () => undefined),
  }
}

describe('Lane world runtime bridge', () => {
  it('registers every 3D destination site plus home in one registry', () => {
    const registry = laneDestinationRegistry()
    expect(registry.size).toBe(DESTINATION_SITES.length + 1)
    for (const site of DESTINATION_SITES) {
      expect(registry.get(site.destinationId)?.name).toBe(site.name)
    }
    expect(registry.get('orvyne-home')?.kind).toBe('home')
  })

  it('drives the destination session through enter and exit', async () => {
    const services = fakeServices()
    const runtime = createLaneWorldRuntime({ services })
    const site = DESTINATION_SITES[0]

    const destination = await runtime.enter(site.destinationId)
    expect(destination.id).toBe(site.destinationId)
    expect(runtime.state.status).toBe('active')
    expect(runtime.state.destinationId).toBe(site.destinationId)
    expect(services.entered).toEqual([site.destinationId])

    await runtime.exit()
    expect(runtime.state.status).toBe('idle')
    expect(services.exited).toEqual([site.destinationId])
    runtime.dispose()
  })

  it('rejects unknown destinations instead of inventing one', async () => {
    const runtime = createLaneWorldRuntime({ services: fakeServices() })
    await expect(runtime.enter('nowhere')).rejects.toThrow(/Unknown destination/)
    expect(runtime.state.status).toBe('failed')
    runtime.dispose()
  })
})
