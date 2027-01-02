import { useCallback, useEffect, useState } from 'react'
import type { ThriftMarket } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'

export function ThriftPanel({ dayIndex, onSay, onFashionChanged }: {
  dayIndex: number; onSay: (line: string) => void; onFashionChanged?: () => void
}) {
  const gw = useGameRuntime().gateway
  const [market, setMarket] = useState<ThriftMarket | null>(null)
  const [error, setError] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)
  const [hint, setHint] = useState('')
  const [upcycled, setUpcycled] = useState<string[]>([])

  const load = useCallback(async () => {
    try {
      setMarket(await gw.style.getThriftMarket(dayIndex))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Thrift Market unavailable.')
    }
  }, [dayIndex])

  useEffect(() => { void load() }, [load])

  const buy = async (listingId: string) => {
    setBusyId(listingId); setError('')
    try {
      const next = await gw.style.buyThrift(listingId, dayIndex)
      if (next.upcycle_hint) setHint(next.upcycle_hint)
      if (next.luna_line) onSay(next.luna_line)
      onFashionChanged?.()
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Purchase failed.')
    } finally { setBusyId(null) }
  }

  const upcycle = async (listingId: string) => {
    setBusyId(listingId); setError('')
    try {
      const next = await gw.style.upcycleThrift(listingId)
      setUpcycled(prev => [...prev, listingId])
      if (next.luna_line) onSay(next.luna_line)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upcycle failed.')
    } finally { setBusyId(null) }
  }

  if (error && !market) return <p className="ory-error" role="alert">{error}</p>
  if (!market) return <p className="ory-note">Setting up the stalls…</p>
  return (
    <div className="ory-style-panel">
      <div className="ory-style-rank-row">
        <span>♻ Green Score <strong>{market.green_score}</strong> · {market.thrift_buys} thrift buys</span>
        <span>⛁ {market.wallet_credits} ORV</span>
      </div>
      <p className={market.is_open ? 'ory-lead' : 'ory-note'}>{market.luna_line}</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {hint && <p className="ory-note">Upcycle idea: {hint}</p>}
      {market.stalls.map(stall => (
        <section key={stall.seller}>
          <h3 className="ory-mission-season">{stall.seller}’s rail</h3>
          {stall.items.map(item => (
            <div key={item.listing_id} className="ory-style-item-row">
              <span className="ory-style-tile" style={{ background: item.color }} aria-hidden />
              <div className="ory-style-item-copy">
                <strong>{item.name}</strong>
                <small>{item.condition} · ♻ {item.sustainability_score}/100 · <s>{item.original_price}</s> → <b>{item.price} ORV</b> · +{item.green_gain} Green</small>
                <small>{item.story}</small>
              </div>
              {item.owned ? (
                upcycled.includes(item.listing_id)
                  ? <em>Upcycled ✓</em>
                  : (
                    <button type="button" className="ory-btn ory-btn--ghost" disabled={busyId === item.listing_id} onClick={() => void upcycle(item.listing_id)}>
                      Upcycle +5
                    </button>
                  )
              ) : (
                <button
                  type="button" className="ory-btn ory-btn--primary" disabled={!market.is_open || busyId === item.listing_id}
                  onClick={() => void buy(item.listing_id)}
                >
                  {busyId === item.listing_id ? '…' : market.is_open ? 'Buy' : 'Market closed'}
                </button>
              )}
            </div>
          ))}
        </section>
      ))}
    </div>
  )
}
