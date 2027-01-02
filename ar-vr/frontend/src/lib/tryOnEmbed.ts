/** Resolve the embedded TryOn studio's URL without allowing script/data URLs. */
export const DEFAULT_TRYON_STUDIO_URL = 'http://localhost:3002'

export function tryOnStudioUrl(raw?: string | null): string {
  const value = (raw ?? '').trim()
  if (!value) return DEFAULT_TRYON_STUDIO_URL
  if (/^(?:javascript|data|vbscript):/i.test(value)) return DEFAULT_TRYON_STUDIO_URL
  try {
    const parsed = new URL(value, typeof window !== 'undefined' ? window.location.origin : 'http://localhost')
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return DEFAULT_TRYON_STUDIO_URL
    return value.replace(/\/+$/, '')
  } catch {
    return DEFAULT_TRYON_STUDIO_URL
  }
}

export function configuredTryOnStudioUrl(): string {
  const env = (import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
  return tryOnStudioUrl(env?.VITE_TRYON_FRONTEND_URL)
}
