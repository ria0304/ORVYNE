import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('venue and editor render with measured frame statistics', async ({ browser, request }) => {
  test.setTimeout(180000)
  const email = `venue-perf-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  const token = (await registration.json()).access_token as string
  const page = await browser.newPage()
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  try {
    await page.goto('/studio')
    const started = Date.now()
    await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
    const venue = page.getByRole('dialog', { name: /venue$/ })
    await expect(venue).toBeVisible({ timeout: 30000 })
    const venueOpenMs = Date.now() - started
    const venueHud = page.getByRole('status', { name: 'Venue performance' })
    await expect(venueHud).toContainText('fps', { timeout: 30000 })
    await page.waitForTimeout(2500)
    const venueStats = await venueHud.innerText()
    const venueFps = Number(/([\d.]+) fps/.exec(venueStats)?.[1] ?? 0)

    await page.getByRole('button', { name: 'Edit venue' }).click()
    const editorHud = page.getByRole('status', { name: 'Editor performance' })
    await expect(editorHud).toContainText('fps', { timeout: 30000 })
    await page.waitForTimeout(2500)
    const editorStats = await editorHud.innerText()
    const editorFps = Number(/([\d.]+) fps/.exec(editorStats)?.[1] ?? 0)
    const draws = /([\d]+) draws/.exec(editorStats)?.[1] ?? 'n/a'

    const report = { venueOpenMs, venueStats, venueFps, editorStats, editorFps, editorDrawCalls: draws }
    console.log(`VENUE_PERFORMANCE ${JSON.stringify(report)}`)

    expect(venueOpenMs).toBeLessThan(30000)
    expect(venueFps).toBeGreaterThan(0)
    expect(editorFps).toBeGreaterThan(0)
  } finally {
    await page.close()
  }
})
