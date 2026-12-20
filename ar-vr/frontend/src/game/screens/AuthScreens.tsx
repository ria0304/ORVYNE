import { useEffect, useState, type ReactNode } from 'react'
import { useAuth } from '../../lib/auth'
import { ApiError, api } from '../../lib/api'

function recoveryTokenFromUrl(): string {
  try {
    return new URLSearchParams(globalThis.location?.search ?? '').get('recovery_token') ?? ''
  } catch {
    return ''
  }
}

const STYLE_TIPS = [
  'Warm neutrals read smart-casual at Studio 12.',
  'Rainy days reward layers — neighbours notice practical shoes.',
  'Re-wearing a favourite in a new combination earns originality.',
  'The Lane crowns at dusk: lamps, windows and the café sign all wake.',
  'Luna remembers what Ines said about your last look.',
]

/**
 * Elegant loading overlay (Pack 2, F2.6): honest staged steps — the tips
 * rotate while real gateway hydration runs; no fake progress percentage.
 */
export function LoadingPanel() {
  const [tipIndex, setTipIndex] = useState(0)
  useEffect(() => {
    const id = globalThis.setInterval(() => setTipIndex(i => (i + 1) % STYLE_TIPS.length), 2600)
    return () => globalThis.clearInterval(id)
  }, [])
  return (
    <div className="ory-loading" role="status" aria-label="Loading ORVYNE">
      <p className="ory-eyebrow">Entering ORVYNE Lane</p>
      <div className="ory-loading-bar" aria-hidden><span /></div>
      <p className="ory-loading-step">Account · avatar · outfit · the Lane…</p>
      <p className="ory-loading-tip">Style tip — {STYLE_TIPS[tipIndex]}</p>
    </div>
  )
}

/**
 * Sign-in gate (extracted from OrvyneGame.tsx in Pack 2 to keep the shell
 * under the 500-line budget). One ORVYNE account only — no per-service
 * logins, no embedded service frontends.
 */
export function LoginPanel() {
  const { login, register, loginAsGuest } = useAuth()
  const [mode, setMode] = useState<'login' | 'register' | 'recover' | 'reset'>(() => (recoveryTokenFromUrl() ? 'reset' : 'login'))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [recoveryToken, setRecoveryToken] = useState(recoveryTokenFromUrl)
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    setBusy(true)
    setError('')
    setNote('')
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, password, fullName || email.split('@')[0])
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not sign in.')
    } finally {
      setBusy(false)
    }
  }
  const submitRecoveryRequest = async () => {
    setBusy(true)
    setError('')
    setNote('')
    try {
      const res = await api<{ message?: string }>('/api/auth/recover/request', {
        method: 'POST', body: JSON.stringify({ email }),
      })
      setNote(res.message ?? 'If that email is registered, a recovery link has been sent.')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The recovery request could not be sent.')
    } finally {
      setBusy(false)
    }
  }
  const submitRecoveryConfirm = async () => {
    if (newPassword.length < 8) { setError('Use at least 8 characters for your new password.'); return }
    if (newPassword !== confirmPassword) { setError('The two passwords do not match.'); return }
    setBusy(true)
    setError('')
    setNote('')
    try {
      await api('/api/auth/recover/confirm', {
        method: 'POST', body: JSON.stringify({ token: recoveryToken.trim(), new_password: newPassword }),
      })
      setMode('login')
      setPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setRecoveryToken('')
      setNote('Password updated — sign in with your new password.')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'The password could not be updated.')
    } finally {
      setBusy(false)
    }
  }
  const showEmail = mode === 'login' || mode === 'register' || mode === 'recover'
  return (
    <main className="ory-login">
      <div className="ory-login-card">
        <p className="ory-eyebrow">One login · one avatar · one world</p>
        <h1>ORVYNE</h1>
        <p>
          {mode === 'login' ? 'Return to your Lane.'
            : mode === 'register' ? 'Create one ORVYNE account and keep everything in the world.'
            : mode === 'recover' ? 'Enter your account email to request a recovery link.'
            : 'Choose a new password for your ORVYNE account.'}
        </p>
        {showEmail && <label><span>Email</span><input type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="email" /></label>}
        {mode === 'register' && <label><span>Name</span><input value={fullName} onChange={e => setFullName(e.target.value)} autoComplete="name" /></label>}
        {(mode === 'login' || mode === 'register') && <label><span>Password</span><input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>}
        {mode === 'reset' && (
          <>
            <label><span>Recovery code</span><input value={recoveryToken} onChange={e => setRecoveryToken(e.target.value)} autoComplete="one-time-code" /></label>
            <label><span>New password</span><input type="password" value={newPassword} onChange={e => setNewPassword(e.target.value)} autoComplete="new-password" /></label>
            <label><span>Confirm new password</span><input type="password" value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} autoComplete="new-password" /></label>
          </>
        )}
        {note && <p className="ory-note" role="status">{note}</p>}
        {error && <p className="ory-error" role="alert">{error}</p>}
        {(mode === 'login' || mode === 'register') && (
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !email || !password} onClick={() => void submit()}>
            {busy ? 'Connecting…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        )}
        {mode === 'recover' && (
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !email} onClick={() => void submitRecoveryRequest()}>
            {busy ? 'Sending…' : 'Send recovery link'}
          </button>
        )}
        {mode === 'reset' && (
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !recoveryToken || !newPassword} onClick={() => void submitRecoveryConfirm()}>
            {busy ? 'Saving…' : 'Set new password'}
          </button>
        )}
        {mode === 'login' && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode('recover'); setError(''); setNote('') }}>
            Forgot password?
          </button>
        )}
        {(mode === 'login' || mode === 'register') && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); setNote('') }}>
            {mode === 'login' ? 'Create an account' : 'I already have an account'}
          </button>
        )}
        {(mode === 'recover' || mode === 'reset') && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode('login'); setError(''); setNote('') }}>
            Back to sign in
          </button>
        )}
        {mode === 'recover' && (
          <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode('reset'); setError(''); setNote('') }}>
            I already have a recovery code
          </button>
        )}
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => loginAsGuest()}>
          Play as guest — offline, saves on this device
        </button>
        <p className="ory-note">No service logins, no embedded service frontends. ORVYNE talks to its gateway only.</p>
      </div>
    </main>
  )
}

export function Gate({ children }: { children: ReactNode }) {
  const { user, checking, restoreError, retryRestore, logout } = useAuth()
  if (checking) return <main className="ory-boot"><LoadingPanel /></main>
  if (restoreError) {
    return (
      <main className="ory-boot">
        <div className="ory-login-card">
          <p className="ory-error" role="alert">{restoreError}</p>
          <div className="ory-row">
            <button type="button" className="ory-btn" onClick={retryRestore}>Retry</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void logout()}>Use another account</button>
          </div>
        </div>
      </main>
    )
  }
  return user ? <>{children}</> : <LoginPanel />
}
