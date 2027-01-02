import { describe, expect, it } from 'vitest'
import { withTimeout } from './withTimeout'

describe('withTimeout', () => {
  it('returns the value when the promise settles in time', async () => {
    await expect(withTimeout(Promise.resolve('value'), 50, 'fallback')).resolves.toBe('value')
  })

  it('returns the fallback when the promise is too slow', async () => {
    const slow = new Promise<string>(resolve => setTimeout(() => resolve('late'), 50))
    await expect(withTimeout(slow, 5, 'fallback')).resolves.toBe('fallback')
  })

  it('propagates a rejection of the original promise', async () => {
    await expect(withTimeout(Promise.reject(new Error('boom')), 50, 'fallback')).rejects.toThrow('boom')
  })
})
