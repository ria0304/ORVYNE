import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { MALL_STORES } from '../lib/mall'
import {
  addToCart, cartTotal, productsFor, removeFromCart,
  type CartLine, type MallState,
} from '../lib/mallCatalog'
import type { MallPurchaseResult } from '../lib/mallApi'

export interface MallShopProps {
  storeId: string
  state: MallState
  onChange: (next: MallState) => void
  /** Commits the cart to the gateway; the server validates credits and stock. */
  onCheckout: (lines: CartLine[]) => Promise<MallPurchaseResult>
  onClose: () => void
  walletStatus: 'loading' | 'ready' | 'error'
  walletError?: string | null
  onRetryWallet?: () => void
}

/**
 * Goods shop panel for the Galleria shops that are not station shops.
 *
 * Credits are in-world only; there is no payment service. Checkout is a
 * server-authoritative, all-or-nothing purchase, so the displayed balance and
 * stock always come back from the gateway after a successful payment.
 */
export function MallShop({
  storeId, state, onChange, onCheckout, onClose, walletStatus, walletError, onRetryWallet,
}: MallShopProps) {
  const store = MALL_STORES.find(s => s.id === storeId)
  const products = productsFor(storeId)
  const ref = useRef<HTMLDivElement>(null)
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)
  const [paying, setPaying] = useState(false)
  useFocusTrap(ref)

  useEffect(() => {
    const onEscape = (event: KeyboardEvent) => {
      if (event.code !== 'Escape') return
      event.preventDefault()
      onClose()
    }
    window.addEventListener('keydown', onEscape)
    return () => window.removeEventListener('keydown', onEscape)
  }, [onClose])

  if (walletStatus !== 'ready') {
    const failed = walletStatus === 'error'
    return (
      <div ref={ref} role="dialog" aria-modal="true" aria-label={failed ? 'Wallet unavailable' : 'Loading wallet'} tabIndex={-1} className="ory-station" data-testid="mall-shop">
        <div className="ory-station-head">
          <div>
            <p className="ory-eyebrow">Orvyne Galleria</p>
            <h2>{failed ? 'Wallet unavailable' : 'Opening wallet'}</h2>
          </div>
          <button type="button" className="ory-station-close" aria-label="Close shop" onClick={onClose}>Close</button>
        </div>
        <div className="ory-station-body">
          <p role={failed ? 'alert' : 'status'} aria-live="polite" style={{ margin: 0, color: failed ? 'var(--ory-danger, #e08a8a)' : 'var(--ory-muted)' }}>
            {failed ? (walletError || 'The mall wallet could not be loaded.') : 'Loading your credits and mall stock…'}
          </p>
          {failed && onRetryWallet && (
            <button type="button" className="ory-station-close" style={{ marginTop: 12 }} onClick={onRetryWallet}>Try again</button>
          )}
        </div>
      </div>
    )
  }

  if (!store || !products.length) {
    return (
      <div ref={ref} role="dialog" aria-modal="true" aria-label="Shop" tabIndex={-1} className="ory-station" data-testid="mall-shop">
        <div className="ory-station-head"><h2>Shop unavailable</h2>
          <button type="button" className="ory-station-close" aria-label="Close shop" onClick={onClose}>Close</button></div>
        <div className="ory-station-body"><p style={{ margin: 0 }}>This shop has nothing on sale right now.</p></div>
      </div>
    )
  }

  const priceOf = new Map(products.map(p => [p.id, p]))
  const lines = state.cart.filter(l => priceOf.has(l.productId))
  const total = cartTotal({ ...state, cart: lines })

  const add = (productId: string) => {
    const next = addToCart(state, productId)
    if (next === state) setMessage({ tone: 'error', text: 'No more of that item in stock.' })
    else { setMessage(null); onChange(next) }
  }
  const pay = async () => {
    if (!lines.length || paying) return
    setPaying(true)
    setMessage(null)
    try {
      const result = await onCheckout(lines)
      if (!result.ok) {
        setMessage({ tone: 'error', text: result.message })
        return
      }
      onChange({ ...result.state, cart: state.cart.filter(l => !priceOf.has(l.productId)) })
      setMessage({ tone: 'ok', text: `Paid ${result.total} credits.` })
    } finally {
      setPaying(false)
    }
  }

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label={`${store.label} shop`} tabIndex={-1} className="ory-station" data-testid="mall-shop" data-store={store.id}>
      <div className="ory-station-head">
        <div>
          <p className="ory-eyebrow">Orvyne Galleria</p>
          <h2>{store.label}</h2>
        </div>
        <button type="button" className="ory-station-close" aria-label="Close shop" onClick={onClose}>Close</button>
      </div>
      <div className="ory-station-body">
        <p data-testid="mall-credits" style={{ margin: '0 0 12px' }}>Credits: <strong>{state.credits}</strong> <small style={{ color: 'var(--ory-muted)' }}>(in-world currency, not money)</small></p>
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 8 }}>
          {products.map(p => {
            const left = state.stock[p.id] ?? 0
            const inCart = state.cart.find(l => l.productId === p.id)?.qty ?? 0
            const owned = state.owned[p.id] ?? 0
            return (
              <li key={p.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                <span>
                  {p.name} <small style={{ color: 'var(--ory-muted)' }}>· {p.price} cr · {left > 0 ? `${left} left` : 'sold out'}{owned ? ` · you own ${owned}` : ''}</small>
                </span>
                <button type="button" className="ory-station-close" disabled={left - inCart < 1} aria-label={`Add ${p.name} to cart`} onClick={() => add(p.id)}>Add</button>
              </li>
            )
          })}
        </ul>
        <h3 style={{ margin: '16px 0 6px', fontSize: 'inherit' }}>Cart</h3>
        {lines.length === 0
          ? <p style={{ margin: 0, color: 'var(--ory-muted)' }}>Nothing in your cart.</p>
          : (
            <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 6 }} data-testid="mall-cart">
              {lines.map(l => (
                <li key={l.productId} style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                  <span>{priceOf.get(l.productId)!.name} × {l.qty}</span>
                  <button type="button" className="ory-station-close" aria-label={`Remove ${priceOf.get(l.productId)!.name}`} onClick={() => onChange(removeFromCart(state, l.productId))}>Remove</button>
                </li>
              ))}
            </ul>
          )}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
          <span>Total: <strong>{total}</strong> cr</span>
          <button type="button" className="ory-station-close" disabled={!lines.length || paying} onClick={pay}>{paying ? 'Paying…' : 'Pay with credits'}</button>
        </div>
        <p role="status" aria-live="polite" data-testid="mall-message" style={{ margin: '10px 0 0', minHeight: '1.4em', color: message?.tone === 'error' ? 'var(--ory-danger, #e08a8a)' : 'var(--ory-gold-bright)' }}>
          {message?.text ?? ''}
        </p>
      </div>
    </div>
  )
}
