"use client";

import { useCallback, useEffect, useState } from "react"
import { useGameRuntime } from "../runtime/useGameRuntime"
import { ProductionOrder } from "../../net/fashionApi"

export function ProductionPanel({ onFashionChanged }: { onFashionChanged?: () => void }) {
  const runtime = useGameRuntime()
  const [orders, setOrders] = useState<ProductionOrder[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    setBusy(true)
    runtime.gateway.fashion.listProductionOrders()
      .then((data: any) => { if (active) setOrders(data.orders ?? []) })
      .catch((err: any) => { if (active) setError(err instanceof Error ? err.message : 'Production orders unavailable') })
      .finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [])

  const cancel = useCallback((orderId: string) => {
    // Would call gateway to cancel production
  }, [])

  const advance = useCallback((orderId: string, progress: number) => {
    // Would call gateway to advance production
  }, [])

  if (error && !orders.length) return <p className="ory-error" role="alert">{error}</p>
  if (!orders.length) return <p className="ory-note">No active production orders</p>

  return (
    <section aria-label="Production orders">
      <h3>Production Orders</h3>
      {orders.map((ord) => (
        <div key={ord.order_id} className="ory-production-card">
          <div className="ory-production-row">
            <strong>{ord.item_name}</strong>
            <span>{ord.quantity} × {ord.category}</span>
          </div>
          <div className="ory-production-row">
            <small>Started: {ord.started_at ? new Date(ord.started_at).toLocaleDateString() : '—'}</small>
            <small>Progress: {ord.progress}%</small>
          </div>
          <div className="ory-production-row">
            <small>Remaining: {ord.quantity - ord.progress}</small>
            <button
              type="button"
              className="ory-btn ory-btn--ghost ory-btn--small"
              onClick={() => advance(ord.order_id, ord.progress + 1)}
              disabled={ord.progress >= ord.quantity}
            >
              Advance
            </button>
            {ord.progress < ord.quantity && (
              <button
                type="button"
                className="ory-btn ory-btn--ghost ory-btn--small"
                onClick={() => cancel(ord.order_id)}
              >
                Cancel
              </button>
            )}
          </div>
        </div>
      ))}
    </section>
  )
}
