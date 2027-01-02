import { describe, expect, it } from 'vitest'
import { accountExportFilename, accountExportJson } from './accountExport'

describe('account data export helpers', () => {
  it('uses an ISO date in the download filename', () => {
    expect(accountExportFilename(new Date('2026-12-18T15:04:05Z'))).toBe('orvyne-account-2026-12-18.json')
  })

  it('serialises the payload as readable JSON', () => {
    const text = accountExportJson({ format: 'orvyne-account-export-v1', tables: { avatar_profiles: [{ user_id: 'u1' }] } })
    expect(JSON.parse(text)).toEqual({
      format: 'orvyne-account-export-v1',
      tables: { avatar_profiles: [{ user_id: 'u1' }] },
    })
    expect(text).toContain('\n  "format"')
  })
})
