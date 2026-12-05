import { useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Field } from '../components/ui'

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not read image'))
    reader.readAsDataURL(file)
  })
}

const FEATURES = [
  { title: 'Your home', detail: 'A floor plan becomes a walkable world.' },
  { title: 'Your avatar', detail: 'One identity across every experience.' },
  { title: 'Luna', detail: 'A companion who lives inside the world.' },
]

/** The one ORVYNE login. WYA and TryOn accounts are linked behind the scenes. */
export function LoginPage() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [fullBodyImage, setFullBodyImage] = useState<string | null>(null)
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const onImageChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) { setFullBodyImage(null); setImagePreview(null); return }
    try {
      const dataUrl = await readFileAsDataUrl(file)
      setFullBodyImage(dataUrl)
      setImagePreview(dataUrl)
    } catch {
      setError('Could not read the selected image.')
    }
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setBusy(true)
    try {
      if (mode === 'login') {
        await login(email, password)
      } else {
        await register(email, password, fullName)
        // Save full body picture for avatar (if provided)
        if (fullBodyImage) {
          try {
            await api('/api/identity/avatar', {
              method: 'PUT',
              body: JSON.stringify({
                display_name: fullName.trim(),
                avatar_type: 'human',
                primary_color: '#6c5ce7',
                secondary_color: '#a29bfe',
                full_body_image: fullBodyImage,
              }),
            })
          } catch {
            // avatar save is best-effort; account already created
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
    } finally {
      setBusy(false)
    }
  }

  const switchMode = () => {
    setMode(mode === 'login' ? 'register' : 'login')
    setError(null)
    setFullBodyImage(null)
    setImagePreview(null)
  }

  return (
    <div className="ory-login">
      <section className="ory-login-art" aria-label="About ORVYNE">
        <div className="ory-login-orb" aria-hidden />
        <div className="ory-login-brand">
          <p className="ory-eyebrow">A persistent virtual life</p>
          <div className="ory-login-wordmark">ORVY<span>NE</span></div>
          <p className="ory-login-tagline">
            Your home, your avatar, your companion and your own corner of a living
            neighbourhood — connected in one immersive world.
          </p>
        </div>
        <ul className="ory-login-features" aria-label="What awaits you">
          {FEATURES.map(feature => (
            <li className="ory-login-feature" key={feature.title}>
              <strong>{feature.title}</strong>
              <span>{feature.detail}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="ory-login-panel">
        <form
          onSubmit={submit}
          aria-label={mode === 'login' ? 'Sign in' : 'Create account'}
          className="ory-login-card"
        >
          <p className="ory-eyebrow">One ORVYNE identity</p>
          <h1>{mode === 'login' ? 'Welcome home' : 'Begin your world'}</h1>
          <p>One sign-in for your home, wardrobe, try-on, jewellery and Luna.</p>

          {mode === 'register' && (
            <>
              <Field label="Name" htmlFor="full-name">
                <input
                  id="full-name"
                  className="ory-input"
                  value={fullName}
                  onChange={e => setFullName(e.target.value)}
                  autoComplete="name"
                  required
                />
              </Field>
              <Field
                label="Full body photo (for your avatar)"
                htmlFor="full-body-photo"
                hint="Upload a clear full-body photo so we can create your avatar."
              >
                <input
                  id="full-body-photo"
                  type="file"
                  accept="image/*"
                  className="ory-file"
                  onChange={onImageChange}
                  required
                />
              </Field>
              {imagePreview && (
                <div className="ory-photo-frame">
                  <img src={imagePreview} alt="Full body preview" />
                </div>
              )}
            </>
          )}

          <Field label="Email" htmlFor="email">
            <input
              id="email"
              type="email"
              className="ory-input"
              value={email}
              onChange={e => setEmail(e.target.value)}
              autoComplete="email"
              required
            />
          </Field>

          <Field
            label="Password"
            htmlFor="password"
            hint={mode === 'register' ? 'At least 8 characters.' : undefined}
          >
            <input
              id="password"
              type="password"
              className="ory-input"
              value={password}
              onChange={e => setPassword(e.target.value)}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              minLength={mode === 'register' ? 8 : 1}
              required
            />
          </Field>

          {error && <p role="alert" style={{ color: 'var(--ory-danger)', marginTop: 'var(--ory-space-3)' }}>{error}</p>}

          <button type="submit" disabled={busy} className="ory-btn ory-btn--block" style={{ marginTop: 'var(--ory-space-5)' }}>
            {busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
          <button type="button" onClick={switchMode} className="ory-login-switch">
            {mode === 'login' ? 'New here? Create an account' : 'Already have an account? Sign in'}
          </button>
        </form>
      </section>
    </div>
  )
}
