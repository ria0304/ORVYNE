"use client";

import { useCallback, useEffect, useState } from "react"
import { useGameRuntime } from "../../runtime/useGameRuntime"
import type { ProductionOrder } from "../../net/fashionApi"

export function ProductionPanel({ onFashionChanged }: { onFashionChanged?: () => void }) {
  const runtime = useGameRuntime()
  const [orders, setOrders] = useState<ProductionOrder[]>([])
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(() => {
    runtime.gateway.fashion.listProductionOrders()
      .then(setOrders)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Production orders unavailable'))
  }, [runtime])

  useEffect(() => {
    let active = true
    runtime.gateway.fashion.listProductionOrders()
      .then(data => { if (active) setOrders(data) })
      .catch((err: unknown) => { if (active) setError(err instanceof Error ? err.message : 'Production orders unavailable') })
    return () => { active = false }
  }, [runtime])

  const advance = useCallback((orderId: string) => {
    setBusyId(orderId)
    setError(null)
    runtime.gateway.fashion.advanceProduction(orderId, 1)
      .then(() => { refresh(); onFashionChanged?.() })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Could not advance production order'))
      .finally(() => setBusyId(null))
  }, [onFashionChanged, refresh, runtime])

  const cancel = useCallback((orderId: string) => {
    setBusyId(orderId)
    setError(null)
    runtime.gateway.fashion.cancelProduction(orderId)
      .then(() => { refresh(); onFashionChanged?.() })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Could not cancel production order'))
      .finally(() => setBusyId(null))
  }, [onFashionChanged, refresh, runtime])

  if (error && !orders.length) return <p className="ory-error" role="alert">{error}</p>
  if (!orders.length) return <p className="ory-note">No production orders yet.</p>

  return (
    <section aria-label="Production orders">
      <h3>Production Orders</h3>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {orders.map(ord => {
        const progress = Math.max(0, Math.min(100, Number(ord.progress ?? 0)))
        const running = ord.status === 'running'
        return (
          <div key={ord.order_id} className="ory-production-card">
            <div className="ory-production-row">
              <strong>{ord.item_name}</strong>
              <span>{ord.quantity} × {ord.category}</span>
            </div>
            <div className="ory-production-row">
              <small>Status: {ord.status}</small>
              <small>Progress: {progress}%</small>
            </div>
            <div className="ory-production-row">
              <small>Quality {ord.quality ?? '—'} · Cost {ord.cost ?? 0}</small>
              {running && (
                <>
                  <button
                    type="button"
                    className="ory-btn ory-btn--ghost ory-btn--small"
                    disabled={busyId === ord.order_id}
                    onClick={() => advance(ord.order_id)}
                  >
                    Advance 1d
                  </button>
                  <button
                    type="button"
                    className="ory-btn ory-btn--ghost ory-btn--small"
                    disabled={busyId === ord.order_id}
                    onClick={() => cancel(ord.order_id)}
                  >
                    Cancel
                  </button>
                </>
              )}
            </div>
          </div>
        )
      })}
    </section>
  )
}
