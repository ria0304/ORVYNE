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
import {
  avatarFromProfile,
  identityFields,
  identityKey,
  type AvatarIdentityProfile,
} from './lib/avatarProfile'
import { NotFoundPage } from './pages/NotFoundPage'
import { ControllerSettings } from './components/ControllerSettings'
import { useGamepadUiNavigation } from './hooks/useGamepadUiNavigation'
import { WorldServiceOverlay } from './components/WorldServiceOverlay'
import { onWorldServiceRequest, setWorldServiceOpen, type WorldServiceId } from './lib/worldServices'

// three.js is heavy; load it only when the BATISSE route is opened.
const BatissePage = lazy(() => import('./pages/BatissePage').then(m => ({ default: m.BatissePage })))
const AvatarStudio = lazy(() => import('./pages/AvatarStudio').then(m => ({ default: m.AvatarStudio })))
const StudioPage = lazy(() => import('./pages/StudioPage').then(m => ({ default: m.StudioPage })))

const navItems = [
  { to: '/', label: 'World', icon: '◈', accent: 'var(--ory-gold)' },
  { to: '/studio', label: 'Studio', icon: '⌘', accent: 'var(--ory-gold)' },
  { to: '/avatar', label: 'Avatar', icon: '☉', accent: 'var(--ory-gold)' },
  { to: '/wardrobe', label: 'WYA', icon: '⌂', accent: 'var(--ory-wya)' },
  { to: '/tryon', label: 'TryOn', icon: '✦', accent: 'var(--ory-tryon)' },
  { to: '/jewellery', label: 'VELARIS', icon: '◇', accent: 'var(--ory-velaris)' },
  { to: '/luna', label: 'Luna', icon: '❋', accent: 'var(--ory-luna)' },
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
  const hasOwnGamepad = isWorld || location.pathname === '/studio'
  const [controllerOpen, setControllerOpen] = useState(false)
  useGamepadUiNavigation(!hasOwnGamepad && !controllerOpen)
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
              style={{ '--ory-link-accent': item.accent } as React.CSSProperties}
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
        <button className="ory-signout" type="button" aria-label="Controller settings" onClick={() => setControllerOpen(true)}>Controller</button>
        <button className="ory-signout" onClick={() => void logout()}>Sign out</button>
      </div>
      <ControllerSettings open={controllerOpen} onClose={() => setControllerOpen(false)} />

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
  const [worldService, setWorldService] = useState<WorldServiceId | null>(null)
  useEffect(() => {
    const off = onWorldServiceRequest(service => {
      setWorldServiceOpen(true)
      setWorldService(service)
    })
    return () => { off(); setWorldServiceOpen(false) }
  }, [])
  const closeWorldService = useCallback(() => {
    setWorldService(null)
    setWorldServiceOpen(false)
  }, [])
  const [avatarType, setAvatarType] = useState<AvatarType>('human')
  const [avatarColors, setAvatarColors] = useState<AvatarColors>({ primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarProps, setAvatarProps] = useState<AvatarProps>({ type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarReady, setAvatarReady] = useState(false)
  const avatarDisplayNameRef = useRef('')
  const savedIdentityRef = useRef<string | null>(null)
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
    api<AvatarIdentityProfile>('/api/identity/avatar')
      .then(profile => {
        if (!active) return
        avatarDisplayNameRef.current = profile?.display_name ?? ''
        if (profile?.saved) {
          const restored = avatarFromProfile(profile)
          // Remember what the server already has, so restoring is not re-saved.
          savedIdentityRef.current = identityKey(restored)
          setAvatarType(restored.type)
          setAvatarColors({ primary: restored.primary, secondary: restored.secondary })
          setAvatarProps(restored)
        }
        setAvatarReady(true)
      })
      // A failed load must not enable the auto-save below: it would write
      // default avatar values over the user's saved identity.
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!avatarReady) return
    const key = identityKey(avatarProps)
    if (key === savedIdentityRef.current) return
    const timer = window.setTimeout(() => {
      api('/api/identity/avatar', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: avatarDisplayNameRef.current,
          ...identityFields(avatarProps),
        }),
      })
        .then(() => { savedIdentityRef.current = key })
        .catch(() => toast('Avatar changes could not be saved'))
    }, 400)
    return () => window.clearTimeout(timer)
  }, [avatarReady, avatarProps.type, avatarProps.primary, avatarProps.secondary, toast])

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
            <Route path="/studio" element={<StudioPage toast={toast} avatarProps={avatarProps} displayName={user?.full_name} />} />
            <Route path="/wardrobe" element={<WyaPage toast={toast} avatarProps={avatarProps} avatarOutfit={avatarOutfit} onEquipOutfit={item => void equipOutfitItem(item)} onClearOutfitSlot={slot => void clearOutfitSlot(slot)} />} />
            <Route
              path="/tryon"
              element={
                <TryOnPage
                  toast={toast}
                  avatarProps={avatarProps}
                  avatarOutfit={avatarOutfit}
                  onEquipOutfit={item => void equipOutfitItem(item)}
                  onClearOutfitSlot={slot => void clearOutfitSlot(slot)}
                  onRestoreOutfit={items => void applyOutfit(items)}
                />
              }
            />
            <Route path="/jewellery" element={<VelarisPage toast={toast} avatarProps={avatarProps} avatarOutfit={avatarOutfit} onEquipOutfit={item => void equipOutfitItem(item)} onClearOutfitSlot={slot => void clearOutfitSlot(slot)} />} />
            <Route path="/luna" element={<LunaPage toast={toast} />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </Suspense>
      </ShellChrome>

      <WorldServiceOverlay
        service={worldService}
        onClose={closeWorldService}
        toast={toast}
        avatarProps={avatarProps}
        avatarOutfit={avatarOutfit}
        onEquipOutfit={item => void equipOutfitItem(item)}
        onClearOutfitSlot={slot => void clearOutfitSlot(slot)}
        onRestoreOutfit={items => void applyOutfit(items)}
      />

      {message && (
        <div className="ory-toast" role="status">
          {message}
        </div>
      )}
    </BrowserRouter>
  )
}
