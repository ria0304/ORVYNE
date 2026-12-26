export type WorldServiceId = 'wya' | 'tryon' | 'velaris' | 'luna'

export const WORLD_SERVICE_LABELS: Record<WorldServiceId, string> = {
  wya: 'WYA Wardrobe',
  tryon: 'TryOn Fitting Room',
  velaris: 'VELARIS Atelier',
  luna: 'Luna Lounge',
}

const WORLD_SERVICE_EVENT = 'orvyne:open-service'
let serviceOpen = false

export function isWorldServiceId(value: unknown): value is WorldServiceId {
  return value === 'wya' || value === 'tryon' || value === 'velaris' || value === 'luna'
}

export function requestWorldService(service: WorldServiceId): void {
  if (typeof window === 'undefined') return
  window.dispatchEvent(new CustomEvent(WORLD_SERVICE_EVENT, { detail: { service } }))
}

export function onWorldServiceRequest(handler: (service: WorldServiceId) => void): () => void {
  if (typeof window === 'undefined') return () => undefined
  const listener = (event: Event) => {
    const service = (event as CustomEvent<{ service?: unknown }>).detail?.service
    if (isWorldServiceId(service)) handler(service)
  }
  window.addEventListener(WORLD_SERVICE_EVENT, listener)
  return () => window.removeEventListener(WORLD_SERVICE_EVENT, listener)
}

export function setWorldServiceOpen(open: boolean): void {
  serviceOpen = open
}

export function isWorldServiceOpen(): boolean {
  return serviceOpen
}
