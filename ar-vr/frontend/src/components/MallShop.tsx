import { useCallback, useEffect, useRef, useState } from 'react'
import { useFocusTrap } from '../hooks/useFocusTrap'
import { MALL_STORES } from '../lib/mall'
import {
  addToCart, cartTotal, productsFor, removeFromCart,
  type CartLine, type MallState,
} from '../lib/mallCatalog'
import {
  checkoutKeyFor, fetchMallHistory,
  type MallHistory, type MallPurchaseResult,
} from '../lib/mallApi'

export interface MallShopProps {
  storeId: string
  state: MallState
  onChange: (next: MallState) => void
  /** Commits the cart to the gateway; the server validates credits and stock. */
  onCheckout: (lines: CartLine[], idempotencyKey: string) => Promise<MallPurchaseResult>
  onClose: () => void
  walletStatus: 'loading' | 'ready' | 'error'
  walletError?: string | null
  onRetryWallet?: () => void
}

const dateLabel = (iso: string | null): string => {
  if (!iso) return ''
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString()
}

const ledgerLabel = (type: string): string => {
  if (type === 'initial_allocation') return 'Initial credits'
  if (type === 'migration_opening_balance') return 'Migrated balance'
  if (type === 'purchase') return 'Purchase'
  return type.replaceAll('_', ' ')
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
  const [history, setHistory] = useState<MallHistory | null>(null)
  const [historyStatus, setHistoryStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const checkoutAttempt = useRef<{ key: string; signature: string } | null>(null)
  useFocusTrap(ref)

  const loadHistory = useCallback(async () => {
    setHistoryStatus('loading')
    try {
      setHistory(await fetchMallHistory(8))
      setHistoryStatus('ready')
    } catch {
      setHistoryStatus('error')
    }
  }, [])

  useEffect(() => {
    if (walletStatus === 'ready') void loadHistory()
  }, [walletStatus, loadHistory])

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
    const signature = lines.map(l => `${l.productId}:${l.qty}`).sort().join('|')
    const previous = checkoutAttempt.current
    const key = checkoutKeyFor(previous?.key ?? null, previous?.signature ?? '', signature)
    checkoutAttempt.current = { key, signature }
    try {
      const result = await onCheckout(lines, key)
      if (!result.ok) {
        setMessage({ tone: 'error', text: result.message })
        return
      }
      checkoutAttempt.current = null
      onChange({ ...result.state, cart: state.cart.filter(l => !priceOf.has(l.productId)) })
      setMessage({ tone: 'ok', text: result.replayed ? `Already paid ${result.total} credits.` : `Paid ${result.total} credits.` })
      void loadHistory()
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
          <p style={{ margin: '4px 0 0', color: 'var(--ory-muted)', fontSize: '0.82rem' }}>{store.tagline}</p>
        </div>
        <button type="button" className="ory-station-close" aria-label="Close shop" onClick={onClose}>Close</button>
      </div>
      <div className="ory-station-body">
        <p data-testid="mall-credits" style={{ margin: '0 0 12px' }}>Credits: <strong>{state.credits}</strong> <small style={{ color: 'var(--ory-muted)' }}>(in-world currency, not money)</small></p>
        {store.kind === 'shop' && <p style={{ margin: '0 0 12px', color: 'var(--ory-muted)', fontSize: '0.82rem' }}>Walk-up counter service: choose items, add to cart, and check out. Purchases are saved to your wallet and ownership history.</p>}
        {store.id === 'mall-games' && (
          <div style={{ margin: '0 0 12px', padding: 10, border: '1px solid var(--ory-line)', borderRadius: 8 }}>
            <strong style={{ fontSize: '0.85rem' }}>Arcade</strong>
            <p style={{ margin: '4px 0 8px', color: 'var(--ory-muted)', fontSize: '0.8rem' }}>Buy a token, then play a quick arcade round.</p>
            <button type="button" className="ory-station-close" onClick={() => {
              const hasToken = (state.owned['mall-games-0'] ?? 0) > 0 || lines.some(l => l.productId === 'mall-games-0')
              setMessage(hasToken ? { tone: 'ok', text: 'Arcade round complete. High score saved to this session.' } : { tone: 'error', text: 'Buy an Arcade token pack first.' })
            }}>Play arcade round</button>
          </div>
        )}
        {store.id === 'mall-spa' && (
          <div style={{ margin: '0 0 12px', padding: 10, border: '1px solid var(--ory-line)', borderRadius: 8 }}>
            <strong style={{ fontSize: '0.85rem' }}>Spa desk</strong>
            <p style={{ margin: '4px 0 0', color: 'var(--ory-muted)', fontSize: '0.8rem' }}>Purchase a voucher to book a treatment. Vouchers are stored in your mall ownership.</p>
          </div>
        )}
        {store.id === 'mall-books' && (
          <div style={{ margin: '0 0 12px', padding: 10, border: '1px solid var(--ory-line)', borderRadius: 8 }}>
            <strong style={{ fontSize: '0.85rem' }}>Reading nook</strong>
            <p style={{ margin: '4px 0 0', color: 'var(--ory-muted)', fontSize: '0.8rem' }}>Browse titles and buy a book or guide to keep in your purchases.</p>
          </div>
        )}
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
        {historyStatus === 'error' && (
          <p role="status" style={{ margin: '4px 0 0', color: 'var(--ory-muted)', fontSize: '0.85em' }} data-testid="mall-history-error">
            Recent wallet activity could not be loaded.
          </p>
        )}
        {historyStatus === 'ready' && history && (history.purchases.length > 0 || history.transactions.length > 0) && (
          <details style={{ marginTop: 16 }} data-testid="mall-history">
            <summary style={{ cursor: 'pointer' }}>Recent purchases and credit ledger</summary>
            {history.purchases.length > 0 && (
              <section aria-label="Recent purchases" style={{ marginTop: 10 }}>
                <h4 style={{ margin: '0 0 6px', fontSize: 'inherit' }}>Recent purchases</h4>
                <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 8 }}>
                  {history.purchases.slice(0, 5).map(order => (
                    <li key={order.orderId} style={{ borderTop: '1px solid var(--ory-line, rgba(255,255,255,0.12))', paddingTop: 6 }}>
                      <span><strong>{order.total} cr</strong> · {order.storeId.replace(/^mall-/, '').replaceAll('-', ' ')}</span>
                      <ul style={{ listStyle: 'none', margin: '4px 0 0', padding: 0, color: 'var(--ory-muted)', fontSize: '0.9em' }}>
                        {order.lines.map(line => <li key={`${order.orderId}-${line.productId}`}>{line.name} × {line.qty}</li>)}
                      </ul>
                      <small style={{ color: 'var(--ory-muted)' }}>{dateLabel(order.createdAt)}</small>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {history.transactions.length > 0 && (
              <section aria-label="Credit ledger" style={{ marginTop: 12 }}>
                <h4 style={{ margin: '0 0 6px', fontSize: 'inherit' }}>Credit ledger</h4>
                <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 4, color: 'var(--ory-muted)', fontSize: '0.9em' }}>
                  {history.transactions.slice(0, 5).map((entry, index) => (
                    <li key={entry.transactionId ?? `${entry.type}-${index}`} style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                      <span>{ledgerLabel(entry.type)}</span>
                      <span>{entry.amount > 0 ? '+' : ''}{entry.amount} cr · balance {entry.balanceAfter}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </details>
        )}
      </div>
    </div>
  )
}
