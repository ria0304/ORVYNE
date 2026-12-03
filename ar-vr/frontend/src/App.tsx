import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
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

const navItems = [
  { to: '/', label: 'World' },
  { to: '/avatar', label: 'Avatar' },
  { to: '/wardrobe', label: 'WYA' },
  { to: '/tryon', label: 'TryOn' },
  { to: '/jewellery', label: 'VELARIS' },
  { to: '/luna', label: 'Luna' },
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
  if (checking) return <p style={{ color: '#94a3b8', padding: '2rem', background: '#0a0e17', minHeight: '100vh', margin: 0 }}>Restoring your session…</p>
  if (restoreError) return (
    <div style={{ color: '#e2e8f0', padding: '2rem', background: '#0a0e17', minHeight: '100vh' }}>
      <p role="alert" aria-label="Session restore" style={{ color: '#fecaca' }}>{restoreError}</p>
      <button type="button" aria-label="Retry session restore" onClick={retryRestore} style={{ marginRight: 8 }}>Retry</button>
      <button type="button" aria-label="Use another account" onClick={() => void logout()}>Use another account</button>
    </div>
  )
  return user ? <Shell /> : <LoginPage />
}

function Shell() {
  const { user, services, logout } = useAuth()
  const { message, show: toast } = useToast()
  const [avatarType, setAvatarType] = useState<AvatarType>('human')
  const [avatarColors, setAvatarColors] = useState<AvatarColors>({ primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarProps, setAvatarProps] = useState<AvatarProps>({ type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe })
  const [avatarReady, setAvatarReady] = useState(false)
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
    try {
      setAvatarOutfit(await saveAvatarOutfit(items))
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
      avatar_type?: string
      primary_color?: string
      secondary_color?: string
      full_body_image?: string | null
      has_full_body_image?: boolean
      model_spec?: unknown
      generation_status?: string
    }>('/api/identity/avatar')
      .then(profile => {
        if (!active || !profile?.saved) return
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
      .catch(() => undefined)
      .finally(() => { if (active) setAvatarReady(true) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!avatarReady) return
    const timer = window.setTimeout(() => {
      const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
      api('/api/identity/avatar', {
        method: 'PUT',
        body: JSON.stringify({
          display_name: user?.email?.split('@')[0] ?? '',
          avatar_type: avatarProps.type,
          primary_color: hex(avatarProps.primary),
          secondary_color: hex(avatarProps.secondary),
        }),
      }).catch(() => undefined)
    }, 400)
    return () => window.clearTimeout(timer)
  }, [avatarReady, avatarProps.type, avatarProps.primary, avatarProps.secondary, user?.email])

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
      <div style={{ minHeight: '100vh', fontFamily: 'system-ui, -apple-system, sans-serif', background: '#0a0e17', color: '#e0e7ff' }}>
        <nav
          style={{
            background: 'linear-gradient(180deg, #0f172a, #1e293b)',
            padding: '1rem 1.5rem',
            boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
            display: 'flex',
            alignItems: 'center',
            gap: '1rem',
            flexWrap: 'wrap',
          }}
        >
          <div>
            <h2 style={{ margin: 0, fontSize: '1.5rem', letterSpacing: 0.5 }}>ORVYNE</h2>
            <p style={{ margin: 0, opacity: 0.8, fontSize: '0.85rem' }}>Personal Virtual Home & Lifestyle Universe</p>
          </div>
          <div style={{ marginLeft: 'auto', display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
            {navItems.map(item => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                style={({ isActive }) => ({
                  color: isActive ? '#fff' : '#94a3b8',
                  background: isActive ? 'rgba(100,140,180,0.25)' : 'transparent',
                  textDecoration: 'none',
                  fontWeight: 500,
                  padding: '0.5rem 1rem',
                  borderRadius: 6,
                })}
              >
                {item.label}
              </NavLink>
            ))}
            <span title="Linked downstream accounts" style={{ color: '#64748b', fontSize: '0.8rem' }}>
              WYA {services.wya === 'linked' ? '✓' : '✗'} · TryOn {services.tryon === 'linked' ? '✓' : '✗'}
            </span>
            <span style={{ color: '#94a3b8', fontSize: '0.85rem' }}>{user?.email}</span>
            <button onClick={() => void logout()} style={{ background: 'none', border: '1px solid #475569', color: '#cbd5e1', borderRadius: 6, padding: '0.35rem 0.8rem', cursor: 'pointer' }}>
              Sign out
            </button>
          </div>
        </nav>

        <main style={{ maxWidth: 1200, margin: '2rem auto', padding: '0 1rem' }}>
          <Suspense fallback={<p style={{ color: '#64748b' }}>Loading…</p>}>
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
            <Route path="/wardrobe" element={<WyaPage toast={toast} />} />
            <Route
              path="/tryon"
              element={
                <TryOnPage
                  toast={toast}
                  avatarType={avatarType}
                  setAvatarType={setAvatarType}
                  avatarColors={avatarColors}
                  setAvatarColors={setAvatarColors}
                  avatarProps={avatarProps}
                  setAvatarProps={setAvatarProps}
                />
              }
            />
            <Route path="/jewellery" element={<VelarisPage toast={toast} />} />
            <Route path="/luna" element={<LunaPage toast={toast} />} />
          </Routes>
          </Suspense>
        </main>

        {message && (
          <div
            role="status"
            style={{
              position: 'fixed', bottom: 24, left: '50%', transform: 'translateX(-50%)',
              background: '#1e293b', border: '1px solid #334155', padding: '0.75rem 1.25rem',
              borderRadius: 8, zIndex: 100, maxWidth: '90vw',
            }}
          >
            {message}
          </div>
        )}
      </div>
    </BrowserRouter>
  )
}
