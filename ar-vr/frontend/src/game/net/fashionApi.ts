import { api } from '../../lib/api'

export interface WardrobeItem {
  item_id: string
  name?: string
  category?: string
  color?: string
  fabric?: string
  brand?: string
  image_url?: string | null
  source?: string
  price?: number
  description?: string
}

export interface MallProduct {
  id: string
  storeId: string
  name: string
  price: number
  stock: number
  description: string
  category: string
  subcategory: string
  image: string
  destination: string
  previewType: string
  colors: string[]
  sizes: string[]
}

export async function loadWardrobe(): Promise<WardrobeItem[]> {
  const response = await api<{ items?: WardrobeItem[] }>('/api/wardrobe')
  return Array.isArray(response.items) ? response.items : []
}

export async function loadMallCatalog(): Promise<MallProduct[]> {
  const response = await api<{ items?: MallProduct[] }>('/api/mall/catalog')
  return Array.isArray(response.items) ? response.items : []
}

export async function loadOwnedMall(): Promise<Record<string, number>> {
  const response = await api<{ items?: MallProduct[] }>('/api/mall/owned')
  const owned: Record<string, number> = {}
  for (const item of response.items ?? []) {
    if (item.id) owned[item.id] = 1
  }
  return owned
}

export async function buyClothing(product: MallProduct): Promise<{ replayed?: boolean; item?: { item_id?: string } }> {
  const key = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `buy-${Date.now()}-${Math.random().toString(36).slice(2)}`
  return api('/api/mall/clothing/purchase', {
    method: 'POST',
    headers: { 'Idempotency-Key': key },
    body: JSON.stringify({
      store_id: product.storeId,
      items: [{ product_id: product.id, qty: 1 }],
      idempotency_key: key,
    }),
  })
}

export interface PointPack {
  id: string
  name: string
  points: number
  price_paise: number
  price_inr: number
  currency: string
  tag: string | null
}

export interface PointsCatalog {
  packs: PointPack[]
  checkout_enabled: boolean
  key_id: string | null
}

export async function loadPointPacks(): Promise<PointsCatalog> {
  const response = await api<PointsCatalog>('/api/mall/points/packs')
  return {
    packs: Array.isArray(response.packs) ? response.packs : [],
    checkout_enabled: Boolean(response.checkout_enabled),
    key_id: response.key_id ?? null,
  }
}

export interface PointsOrder {
  order_id: string
  pack_id: string
  points: number
  amount_paise: number
  currency: string
  key_id: string
}

export async function createPointsOrder(packId: string): Promise<PointsOrder> {
  return api<PointsOrder>('/api/mall/points/order', {
    method: 'POST',
    body: JSON.stringify({ pack_id: packId }),
  })
}

export async function verifyPointsPayment(
  orderId: string, paymentId: string, signature: string,
): Promise<{ replayed?: boolean; points?: number }> {
  return api('/api/mall/points/verify', {
    method: 'POST',
    body: JSON.stringify({
      razorpay_order_id: orderId,
      razorpay_payment_id: paymentId,
      razorpay_signature: signature,
    }),
  })
}

let razorpayScriptPromise: Promise<boolean> | null = null

/** Load Razorpay Checkout (UPI-first) once, only when a pack is bought. */
export function loadRazorpayScript(): Promise<boolean> {
  if (razorpayScriptPromise) return razorpayScriptPromise
  razorpayScriptPromise = new Promise(resolve => {
    const w = globalThis as unknown as { Razorpay?: unknown }
    if (w.Razorpay) { resolve(true); return }
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.onload = () => resolve(Boolean((globalThis as unknown as { Razorpay?: unknown }).Razorpay))
    script.onerror = () => resolve(false)
    document.head.appendChild(script)
  })
  return razorpayScriptPromise
}
