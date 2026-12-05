import type { CSSProperties, ReactNode } from 'react'

/**
 * Converts a hex colour to rgba with the given alpha. Non-hex values
 * (CSS variables, named colours) are returned unchanged so callers can
 * mix token-based and domain colours safely.
 */
function withAlpha(color: string, alpha: number): string {
  const hex = color.trim()
  if (/^#[0-9a-fA-F]{6}$/.test(hex)) {
    const r = Number.parseInt(hex.slice(1, 3), 16)
    const g = Number.parseInt(hex.slice(3, 5), 16)
    const b = Number.parseInt(hex.slice(5, 7), 16)
    return `rgba(${r}, ${g}, ${b}, ${alpha})`
  }
  if (/^#[0-9a-fA-F]{3}$/.test(hex)) {
    const r = Number.parseInt(hex[1] + hex[1], 16)
    const g = Number.parseInt(hex[2] + hex[2], 16)
    const b = Number.parseInt(hex[3] + hex[3], 16)
    return `rgba(${r}, ${g}, ${b}, ${alpha})`
  }
  return color
}

/** Backwards-compatible card surface. */
export const cardStyle: CSSProperties = {
  padding: 'var(--ory-space-5)',
  background: 'var(--ory-panel)',
  borderRadius: 'var(--ory-radius-lg)',
  marginBottom: 'var(--ory-space-4)',
}

/** Backwards-compatible full-width action button. */
export const buttonStyle = (color: string = 'var(--ory-gold)'): CSSProperties => ({
  width: '100%',
  padding: '0.8rem 1.1rem',
  background: `linear-gradient(180deg, ${withAlpha(color, 0.18)}, ${withAlpha(color, 0.05)})`,
  border: `1px solid ${withAlpha(color, 0.55)}`,
  borderRadius: 'var(--ory-radius-pill)',
  color: 'var(--ory-ivory)',
  fontWeight: 500,
  letterSpacing: '0.02em',
  cursor: 'pointer',
  marginTop: 'var(--ory-space-4)',
  transition: 'transform var(--ory-dur-fast) var(--ory-ease), box-shadow var(--ory-dur-fast), border-color var(--ory-dur-fast)',
})

export type ButtonVariant = 'gold' | 'ghost' | 'solid'

export function Button({
  children,
  variant = 'gold',
  block = false,
  className = '',
  style,
  ...rest
}: {
  children?: ReactNode
  variant?: ButtonVariant
  block?: boolean
  className?: string
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const cls = ['ory-btn', variant === 'ghost' ? 'ory-btn--ghost' : '', block ? 'ory-btn--block' : '', className]
    .filter(Boolean)
    .join(' ')
  const variantStyle: CSSProperties = variant === 'solid'
    ? { background: 'linear-gradient(180deg, var(--ory-gold-bright), var(--ory-gold))', color: '#1a1408', borderColor: 'var(--ory-gold-bright)' }
    : {}
  return (
    <button className={cls} style={{ ...variantStyle, ...style }} {...rest}>
      {children}
    </button>
  )
}

export function Badge({ children, accent = false, className = '', style }: {
  children?: ReactNode
  accent?: boolean
  className?: string
  style?: CSSProperties
}) {
  return (
    <span className={`ory-badge ${accent ? 'ory-badge--accent' : ''} ${className}`.trim()} style={style}>
      {children}
    </span>
  )
}

export function SectionHeading({ eyebrow, title, description, action }: {
  eyebrow?: string
  title: string
  description?: string
  action?: ReactNode
}) {
  return (
    <div className="ory-card-head">
      <div>
        {eyebrow && <span className="ory-eyebrow ory-card-eyebrow">{eyebrow}</span>}
        <h3 className="ory-card-title">{title}</h3>
        {description && <p className="ory-card-desc">{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function EmptyState({ children }: { children?: ReactNode }) {
  return <div className="ory-empty">{children}</div>
}

export function Field({ label, hint, htmlFor, children }: {
  label: string
  hint?: string
  htmlFor?: string
  children: ReactNode
}) {
  return (
    <div className="ory-field">
      <label className="ory-label" htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && <small className="ory-hint">{hint}</small>}
    </div>
  )
}

export function Toast({ message }: { message: string }) {
  return (
    <div className="ory-toast" role="status">
      {message}
    </div>
  )
}

export function Card({
  title,
  color = 'var(--ory-gold)',
  description,
  eyebrow,
  variant = 'glass',
  action,
  className = '',
  children,
}: {
  title: string
  color?: string
  description: string
  eyebrow?: string
  variant?: 'glass' | 'plain'
  action?: ReactNode
  className?: string
  children?: ReactNode
}) {
  return (
    <div className={`ory-card ${variant === 'plain' ? 'ory-card--plain' : ''} ${className}`.trim()}>
      <div className="ory-card-head">
        <div>
          <span
            className="ory-eyebrow ory-card-eyebrow"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}
          >
            <span aria-hidden style={{ width: 7, height: 7, borderRadius: '50%', background: color, boxShadow: `0 0 10px ${withAlpha(color, 0.6)}` }} />
            {eyebrow ?? title.split(' ')[0]}
          </span>
          <h3 className="ory-card-title">{title}</h3>
          <p className="ory-card-desc">{description}</p>
        </div>
        {action}
      </div>
      {children}
    </div>
  )
}
