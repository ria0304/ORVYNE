import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api, BASE_URL } from './lib/api'
import { AuthProvider, useAuth } from './lib/auth'
import { LoginPage } from './pages/LoginPage'
import { useToast } from './hooks/useToast'
import type { AvatarColors, AvatarProps, AvatarType } from './components/AvatarCustomisation'
import {
  avatarOutfitPieces,
  clearAvatarOutfitSlot,
  loadAvatarOutfit,
  saveAvatarOutfit,
  upsertAvatarOutfitItem,
  type AvatarOutfitItem,
  type AvatarOutfitSlot,
} from './lib/avatarOutfit'
import { LunaPage, TryOnPage, VelarisPage, WyaPage } from './pages/SimplePages'
import { normalizeAvatarModel } from './lib/avatarModel'

// three.js is heavy; load it only when the BATISSE route is opened.
const BatissePage = lazy(() => import('./pages/BatissePage').then(m => ({ default: m.BatissePage })))
const AvatarStudio = lazy(() => import('./pages/AvatarStudio').then(m => ({ default: m.AvatarStudio })))
const StudioPage = lazy(() => import('./pages/StudioPage').then(m => ({ default: m.StudioPage })))

const navItems = [
  { to: '/', label: 'World', icon: '◈' },
  { to: '/studio', label: 'Studio', icon: '⌘' },
  { to: '/avatar', label: 'Avatar', icon: '☉' },
  { to: '/wardrobe', label: 'WYA', icon: '⌘' },
  { to: '/tryon', label: 'TryOn', icon: '✦' },
  { to: '/jewellery', label: 'VELARIS', icon: '◇' },
  { to: '/luna', label: 'Luna', icon: '❋' },
]

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  )
}

/** Shows the single ORVYNE login until the user is signed in. */
function Gate() {
  const { user, checking, restoreError, retryRestore, logout } = useAuth()
  if (checking) return (
    <div className="ory-app" style={{ display: 'grid', placeItems: 'center' }}>
      <p className="ory-eyebrow" style={{ padding: '2rem' }}>Entering ORVYNE…</p>
    </div>
  )
  if (restoreError) return (
    <div className="ory-app" style={{ display: 'grid', placeItems: 'center', padding: '2rem' }}>
      <div className="ory-card" style={{ maxWidth: 460 }}>
        <p role="alert" aria-label="Session restore" style={{ color: 'var(--ory-danger)' }}>{restoreError}</p>
        <div className="ory-studio-actions">
          <button className="ory-btn" type="button" aria-label="Retry session restore" onClick={retryRestore}>Retry</button>
          <button className="ory-btn ory-btn--ghost" type="button" aria-label="Use another account" onClick={() => void logout()}>Use another account</button>
        </div>
      </div>
    </div>
  )
  return user ? <Shell /> : <LoginPage />
}

/** Persistent chrome: ambient backdrop, floating dock, account cluster, routed content. */
function ShellChrome({
  user,
  services,
  logout,
  children,
}: {
  user: { email?: string } | null
  services: { wya?: string; tryon?: string }
  logout: () => Promise<void> | void
  children: React.ReactNode
}) {
  const location = useLocation()
  const isWorld = location.pathname === '/' || location.pathname === '/batisse'
  return (
    <div className="ory-app">
      <nav className="ory-dock" aria-label="ORVYNE world navigation">
        <NavLink to="/" className="ory-dock-brand" aria-label="ORVYNE home">
          <span className="ory-dock-crest" aria-hidden>O</span>
          <span className="ory-dock-word" aria-hidden>Orvyne</span>
        </NavLink>
        <div className="ory-dock-list">
          {navItems.map(item => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) => `ory-dock-link${isActive ? ' active' : ''}`}
              title={item.label}
            >
              <span className="ory-dock-icon" aria-hidden>{item.icon}</span>
              <span>{item.label}</span>
            </NavLink>
          ))}
        </div>
        <div className="ory-dock-foot">
          <span className="ory-dock-services" title="Linked downstream accounts">
            <span className={services.wya === 'linked' ? 'on' : 'off'}>WYA {services.wya === 'linked' ? '✓' : '✗'}</span>
            <span className={services.tryon === 'linked' ? 'on' : 'off'}>TryOn {services.tryon === 'linked' ? '✓' : '✗'}</span>
          </span>
        </div>
      </nav>

      <div className="ory-account">
        <span className="ory-account-email" title={user?.email}>{user?.email}</span>
        <button className="ory-signout" onClick={() => void logout()}>Sign out</button>
      </div>

      <main className={`ory-main${isWorld ? ' is-world' : ''}`}>
        <div className="ory-main-inner">
          <div className="ory-route-enter" key={location.pathname}>
            {children}
          </div>
        </div>
      </main>
    </div>
  )
}

function Shell() {
  const { user, services, logout } = useAuth()
  const { message, show: toast } = useToast()
  const [avatarType, setAvatarType] = useState<AvatarType>('human')
  const [avatarColors, setAvatarColors] = useState<AvatarColors>({ primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarProps, setAvatarProps] = useState<AvatarProps>({ type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarReady, setAvatarReady] = useState(false)
  const avatarDisplayNameRef = useRef('')
  const [avatarOutfit, setAvatarOutfit] = useState<AvatarOutfitItem[]>([])

  useEffect(() => {
    let active = true
    loadAvatarOutfit()
      .then(items => { if (active) setAvatarOutfit(items) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  const applyOutfit = useCallback(async (items: AvatarOutfitItem[]) => {
    setAvatarOutfit(items)
    // Shop previews are shown on the avatar but must never persist as worn
    // items: only items the user actually owns/equipped are saved.
    const previews = items.filter(item => item.metadata?.preview === true)
    const persistable = items.filter(item => item.metadata?.preview !== true)
    if (previews.length > 0 && persistable.length === 0) return
    try {
      const saved = await saveAvatarOutfit(persistable)
      setAvatarOutfit(previews.length > 0 ? [...saved, ...previews] : saved)
    } catch {
      toast('Outfit could not be saved')
    }
  }, [toast])

  const equipOutfitItem = useCallback(async (item: AvatarOutfitItem) => {
    await applyOutfit(upsertAvatarOutfitItem(avatarOutfit, item))
  }, [applyOutfit, avatarOutfit])

  const clearOutfitSlot = useCallback(async (slot: AvatarOutfitSlot) => {
    const next = avatarOutfit.filter(item => item.slot !== slot)
    setAvatarOutfit(next)
    try {
      await clearAvatarOutfitSlot(slot)
    } catch {
      toast('Outfit slot could not be cleared')
    }
  }, [avatarOutfit, toast])

  useEffect(() => {
    let active = true
    api<{
      saved?: boolean
      display_name?: string
      avatar_type?: string
      primary_color?: string
      secondary_color?: string
      full_body_image?: string | null
      has_full_body_image?: boolean
      model_spec?: unknown
      generation_status?: string
    }>('/api/identity/avatar')
      .then(profile => {
        if (!active) return
        avatarDisplayNameRef.current = profile?.display_name ?? ''
        if (!profile?.saved) { setAvatarReady(true); return }
        const type = (['human', 'elf', 'cat', 'dog'] as const).includes(profile.avatar_type as AvatarType)
          ? profile.avatar_type as AvatarType : 'human'
        const modelSpec = normalizeAvatarModel(profile.model_spec)
        const hexColor = (value: string | undefined, fallback: number) => {
          const parsed = Number.parseInt(String(value ?? '').replace('#', ''), 16)
          return Number.isFinite(parsed) ? parsed : fallback
        }
        const colors: AvatarColors = modelSpec
          ? {
            primary: hexColor(modelSpec.palette.top, 0x6c5ce7),
            secondary: hexColor(modelSpec.palette.accent, 0xa29bfe),
          }
          : {
            primary: hexColor(profile.primary_color, 0x6c5ce7),
            secondary: hexColor(profile.secondary_color, 0xa29bfe),
          }
        setAvatarType(type)
        setAvatarColors(colors)
        setAvatarProps({
          type,
          ...colors,
          fullBodyImage: profile.full_body_image ?? undefined,
          modelSpec,
        })
      })
      // A failed load must not enable the auto-save below: it would write
      // default avatar values over the user's saved identity.
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!avatarReady) return
    const timer = window.setTimeout(() => {
      const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
      api('/api/identity/avatar', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: avatarDisplayNameRef.current,
          avatar_type: avatarProps.type,
          primary_color: hex(avatarProps.primary),
          secondary_color: hex(avatarProps.secondary),
        }),
      }).catch(() => undefined)
    }, 400)
    return () => window.clearTimeout(timer)
  }, [avatarReady, avatarProps.type, avatarProps.primary, avatarProps.secondary])

  useEffect(() => {
    const ctrl = new AbortController()
    fetch(`${BASE_URL}/api/health`, { signal: ctrl.signal })
      .then(res => {
        if (!res.ok) throw new Error('unavailable')
      })
      .catch(e => {
        if (e?.name !== 'AbortError') toast('ORVYNE backend unavailable')
      })
    return () => ctrl.abort()
  }, [toast])

  return (
    <BrowserRouter>
      <ShellChrome user={user} services={services} logout={logout}>
        <Suspense fallback={<p className="ory-eyebrow" style={{ padding: '2rem' }}>Preparing your world…</p>}>
          <Routes>
            <Route
              path="/"
              element={
                <BatissePage
                  toast={toast}
                  avatarProps={avatarProps}
                  avatarOutfit={avatarOutfit}
                  onEquipOutfit={item => void equipOutfitItem(item)}
                  onClearOutfitSlot={slot => void clearOutfitSlot(slot)}
                  onRestoreOutfit={items => void applyOutfit(items)}
                />
              }
            />
            <Route
              path="/batisse"
              element={
                <BatissePage
                  toast={toast}
                  avatarProps={avatarProps}
                  avatarOutfit={avatarOutfit}
                  onEquipOutfit={item => void equipOutfitItem(item)}
                  onClearOutfitSlot={slot => void clearOutfitSlot(slot)}
                  onRestoreOutfit={items => void applyOutfit(items)}
                />
              }
            />
            <Route
              path="/avatar"
              element={
                <AvatarStudio
                  toast={toast}
                  avatarType={avatarType}
                  setAvatarType={setAvatarType}
                  avatarColors={avatarColors}
                  setAvatarColors={setAvatarColors}
                  avatarProps={avatarProps}
                  setAvatarProps={setAvatarProps}
                  avatarOutfit={avatarOutfitPieces(avatarOutfit)}
                />
              }
            />
            <Route path="/studio" element={<StudioPage toast={toast} />} />
            <Route path="/wardrobe" element={<WyaPage toast={toast} />} />
            <Route
              path="/tryon"
              element={
                <TryOnPage
                  toast={toast}
                  avatarProps={avatarProps}
                  avatarOutfit={avatarOutfit}
                  onEquipOutfit={item => void equipOutfitItem(item)}
                  onClearOutfitSlot={slot => void clearOutfitSlot(slot)}
                />
              }
            />
            <Route path="/jewellery" element={<VelarisPage toast={toast} />} />
            <Route path="/luna" element={<LunaPage toast={toast} />} />
          </Routes>
        </Suspense>
      </ShellChrome>

      {message && (
        <div className="ory-toast" role="status">
          {message}
        </div>
      )}
    </BrowserRouter>
  )
}
