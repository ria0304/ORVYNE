import { useState, type ReactNode } from 'react'
import { useAuth } from '../../lib/auth'
import { ApiError } from '../../lib/api'

/**
 * Sign-in gate (extracted from OrvyneGame.tsx in Pack 2 to keep the shell
 * under the 500-line budget). One ORVYNE account only — no per-service
 * logins, no embedded service frontends.
 */
export function LoginPanel() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, password, fullName || email.split('@')[0])
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not sign in.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="ory-login">
      <div className="ory-login-card">
        <p className="ory-eyebrow">One login · one avatar · one world</p>
        <h1>ORVYNE</h1>
        <p>{mode === 'login' ? 'Return to your Lane.' : 'Create one ORVYNE account and keep everything in the world.'}</p>
        <label><span>Email</span><input type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="email" /></label>
        {mode === 'register' && <label><span>Name</span><input value={fullName} onChange={e => setFullName(e.target.value)} autoComplete="name" /></label>}
        <label><span>Password</span><input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
        {error && <p className="ory-error" role="alert">{error}</p>}
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !email || !password} onClick={() => void submit()}>
          {busy ? 'Connecting…' : mode === 'login' ? 'Sign in' : 'Create account'}
        </button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>
          {mode === 'login' ? 'Create an account' : 'I already have an account'}
        </button>
        <p className="ory-note">No service logins, no embedded service frontends. ORVYNE talks to its gateway only.</p>
      </div>
    </main>
  )
}

export function Gate({ children }: { children: ReactNode }) {
  const { user, checking, restoreError, retryRestore, logout } = useAuth()
  if (checking) return <main className="ory-boot"><p className="ory-eyebrow">Entering ORVYNE…</p></main>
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
