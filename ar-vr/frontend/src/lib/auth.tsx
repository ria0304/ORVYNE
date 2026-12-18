import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ApiError, clearToken, SIGNED_OUT_EVENT } from './api'

export type ServiceLink = 'linked' | 'not_linked' | 'unavailable' | 'failed' | 'rate_limited'

export interface OrvyneUser {
  id: string
  email: string
  full_name: string
}

interface AuthState {
  user: OrvyneUser | null
  services: Record<string, ServiceLink>
  /** true while the stored token is being checked on first load */
  checking: boolean
  restoreError: string | null
  retryRestore: () => void
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, fullName: string) => Promise<void>
  logout: () => Promise<void>
  /** Local-only guest session: the Lane stays playable with the gateway down. */
  isGuest: boolean
  loginAsGuest: () => void
}

export const GUEST_KEY = 'orvyne_guest'
export const GUEST_USER: OrvyneUser = { id: 'guest-local', email: 'guest@orvyne.local', full_name: 'Guest Neighbour' }

export function isGuestSession(): boolean {
  try {
    return globalThis.localStorage?.getItem(GUEST_KEY) === '1'
  } catch {
    return false
  }
}

export function setGuestSession(on: boolean): void {
  try {
    if (on) globalThis.localStorage?.setItem(GUEST_KEY, '1')
    else globalThis.localStorage?.removeItem(GUEST_KEY)
  } catch {
    /* storage unavailable: the guest session lasts until reload */
  }
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<OrvyneUser | null>(() => (isGuestSession() ? GUEST_USER : null))
  const [services, setServices] = useState<Record<string, ServiceLink>>({})
  const [checking, setChecking] = useState<boolean>(() => !isGuestSession())
  const [restoreError, setRestoreError] = useState<string | null>(null)
  const [restoreAttempt, setRestoreAttempt] = useState(0)
  const [isGuest, setIsGuest] = useState<boolean>(() => isGuestSession())

  const apply = useCallback((res: { access_token?: string; user: OrvyneUser; services: Record<string, ServiceLink> }, clearLegacy = false) => {
    if (clearLegacy) clearToken()
    setGuestSession(false)
    setIsGuest(false)
    setUser(res.user)
    setServices(res.services ?? {})
    setRestoreError(null)
  }, [])

  // Restore the httpOnly cookie session (or a legacy Bearer token) via /me.
  useEffect(() => {
    if (isGuestSession()) {
      setChecking(false)
      return
    }
    let cancelled = false
    setChecking(true)
    setRestoreError(null)
    const restore = async () => {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          const res = await api('/api/auth/me')
          if (!cancelled) {
            apply(res)
            setRestoreError(null)
            setChecking(false)
          }
          return
        } catch (e) {
          if (e instanceof ApiError && e.status === 401) {
            if (!cancelled) {
              clearToken()
              setUser(null)
              setServices({})
              setRestoreError(null)
              setChecking(false)
            }
            return
          }
          if (attempt === 1 && !cancelled) {
            setRestoreError('Could not restore your session because the ORVYNE gateway is unavailable.')
            setChecking(false)
            return
          }
        }
      }
    }
    void restore()
    return () => {
      cancelled = true
    }
  }, [apply, restoreAttempt])

  // Any 401 elsewhere in the app (expired token) signs the user out.
  // A guest session holds no token, so gateway 401s must never evict it.
  useEffect(() => {
    const onSignedOut = () => {
      if (isGuestSession()) return
      setUser(null)
      setServices({})
      setIsGuest(false)
    }
    globalThis.addEventListener(SIGNED_OUT_EVENT, onSignedOut)
    return () => globalThis.removeEventListener(SIGNED_OUT_EVENT, onSignedOut)
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    apply(await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }), true)
  }, [apply])

  const register = useCallback(async (email: string, password: string, fullName: string) => {
    apply(await api('/api/auth/register', { method: 'POST', body: JSON.stringify({ email, password, full_name: fullName }) }), true)
  }, [apply])

  const retryRestore = useCallback(() => setRestoreAttempt(attempt => attempt + 1), [])

  const loginAsGuest = useCallback(() => {
    clearToken()
    setGuestSession(true)
    setIsGuest(true)
    setUser(GUEST_USER)
    setServices({})
    setRestoreError(null)
    setChecking(false)
  }, [])

  const logout = useCallback(async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' })
    } catch {
      /* the local session is dropped either way */
    }
    clearToken()
    setGuestSession(false)
    setIsGuest(false)
    setUser(null)
    setServices({})
    setRestoreError(null)
  }, [])

  const value = useMemo(
    () => ({ user, services, checking, restoreError, retryRestore, login, register, logout, isGuest, loginAsGuest }),
    [user, services, checking, restoreError, retryRestore, login, register, logout, isGuest, loginAsGuest],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
