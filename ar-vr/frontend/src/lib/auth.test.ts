import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GUEST_USER, isGuestSession, setGuestSession } from './auth'

describe('guest session helpers', () => {
  const storage = new Map<string, string>()

  beforeEach(() => {
    storage.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
      removeItem: (key: string) => void storage.delete(key),
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('defaults to no guest session', () => {
    expect(isGuestSession()).toBe(false)
  })

  it('persists and clears the guest flag', () => {
    setGuestSession(true)
    expect(isGuestSession()).toBe(true)
    setGuestSession(false)
    expect(isGuestSession()).toBe(false)
  })

  it('guest user is a stable local identity, never a server account', () => {
    expect(GUEST_USER.id).toBe('guest-local')
    expect(GUEST_USER.email).toContain('@orvyne.local')
  })
})
