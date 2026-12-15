import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

const heapMb = (hud: string): number | null => {
  const match = /heap ([\d.]+) MB/.exec(hud)
  return match ? Number(match[1]) : null
}

/**
 * Repeated venue transitions must not accumulate heap, WebGL contexts or
 * detached DOM. The browser heap is sampled from the venue HUD after each
 * entry; the assertion is deliberately generous because Chrome collects
 * garbage lazily, but a real per-transition leak grows monotonically.
 */
test('repeated venue transitions do not accumulate memory', async ({ page, request }) => {
  test.setTimeout(300000)
  const email = `venue-lifecycle-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  await page.goto('/studio')
  await page.getByRole('button', { name: 'Explore' }).click()

  const heaps: number[] = []
  for (let cycle = 0; cycle < 8; cycle += 1) {
    await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
    const venue = page.getByRole('dialog', { name: /venue$/ })
    await expect(venue).toBeVisible({ timeout: 30000 })
    const hud = page.getByRole('status', { name: 'Venue performance' })
    await expect(hud).toContainText('fps', { timeout: 30000 })
    const value = heapMb(await hud.innerText())
    if (value !== null) heaps.push(value)
    await page.getByRole('button', { name: 'Leave venue' }).click()
    await expect(venue).toBeHidden()
  }

  const report = { cycles: heaps.length, heapsMb: heaps, growthMb: heaps.length ? heaps[heaps.length - 1] - heaps[0] : null }
  console.log(`VENUE_LIFECYCLE ${JSON.stringify(report)}`)

  expect(pageErrors).toEqual([])
  expect(heaps.length).toBeGreaterThanOrEqual(6)
  // Allow ~24 MB of lazy-GC noise across eight transitions; a leak of the
  // venue scene (geometry, materials, proxies) would exceed this quickly.
  expect(report.growthMb!).toBeLessThan(24)
})
