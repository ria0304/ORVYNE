/** Pure helpers for the Settings → Download my data export. */

export function accountExportFilename(date: Date = new Date()): string {
  const stamp = date.toISOString().slice(0, 10)
  return `orvyne-account-${stamp}.json`
}

export function accountExportJson(payload: unknown): string {
  return JSON.stringify(payload, null, 2)
}
