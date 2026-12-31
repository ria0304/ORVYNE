import { describe, expect, it } from 'vitest'
import { DEFAULT_TRYON_STUDIO_URL, tryOnStudioUrl } from './tryOnEmbed'

describe('tryOnStudioUrl', () => {
  it('uses the local TryOn studio by default and trims trailing slashes', () => {
    expect(tryOnStudioUrl()).toBe(DEFAULT_TRYON_STUDIO_URL)
    expect(tryOnStudioUrl('  https://tryon.example.com/  ')).toBe('https://tryon.example.com')
    expect(tryOnStudioUrl('/tryon-studio/')).toBe('/tryon-studio')
  })

  it('rejects unsafe or unsupported schemes', () => {
    expect(tryOnStudioUrl('javascript:alert(1)')).toBe(DEFAULT_TRYON_STUDIO_URL)
    expect(tryOnStudioUrl('data:text/html,<script>alert(1)</script>')).toBe(DEFAULT_TRYON_STUDIO_URL)
    expect(tryOnStudioUrl('ftp://example.com/tryon')).toBe(DEFAULT_TRYON_STUDIO_URL)
  })
})
