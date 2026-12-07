import { useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { MALL_STORES } from '../lib/mall'
import {
  addToCart, cartTotal, checkout, productsFor, removeFromCart,
  type CheckoutResult, type MallState,
} from '../lib/mallCatalog'

export interface MallShopProps {
  storeId: string
  state: MallState
  onChange: (next: MallState) => void
  onClose: () => void
  /** False when the browser refused to store the wallet, so the shop can say purchases will not survive a reload. */
  persisted: boolean
}

const REASONS: Record<Extract<CheckoutResult, { ok: false }>['reason'], string> = {
  empty: 'Your cart is empty.',
  'unknown-product': 'An item in your cart is no longer sold here. Nothing was charged.',
  'out-of-stock': 'Something in your cart sold out. Nothing was charged.',
  'insufficient-credits': 'Not enough Orvyne credits. Nothing was charged.',
}

/**
 * Goods shop panel for the Galleria shops that are not station shops. Credits are in-world only; there is no
 * payment service. Result text always comes from the real checkout outcome.
 */
export function MallShop({ storeId, state, onChange, onClose, persisted }: MallShopProps) {
  const store = MALL_STORES.find(s => s.id === storeId)
  const products = productsFor(storeId)
  const ref = useRef<HTMLDivElement>(null)
  const [message, setMessage] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null)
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
  const pay = () => {
    // Only this shop's lines are paid for here; anything else in the cart stays put.
    const mine = { ...state, cart: lines }
    const result = checkout(mine)
    if (!result.ok) { setMessage({ tone: 'error', text: REASONS[result.reason] }); return }
    onChange({ ...result.state, cart: state.cart.filter(l => !priceOf.has(l.productId)) })
    setMessage({ tone: 'ok', text: `Paid ${result.total} credits.${persisted ? '' : ' Your browser blocked saving, so this purchase will not survive a reload.'}` })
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
          <button type="button" className="ory-station-close" disabled={!lines.length} onClick={pay}>Pay with credits</button>
        </div>
        <p role="status" aria-live="polite" data-testid="mall-message" style={{ margin: '10px 0 0', minHeight: '1.4em', color: message?.tone === 'error' ? 'var(--ory-danger, #e08a8a)' : 'var(--ory-gold-bright)' }}>
          {message?.text ?? ''}
        </p>
        {!persisted && <small style={{ color: 'var(--ory-muted)' }}>Saving is unavailable in this browser; purchases last until you reload.</small>}
      </div>
    </div>
  )
}
