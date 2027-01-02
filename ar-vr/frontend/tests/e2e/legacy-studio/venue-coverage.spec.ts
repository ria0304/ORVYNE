import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

/**
 * Enter every catalogue destination and prove each one loads a real rendered
 * scene with a working frame loop and a clean exit. A catalogue entry without
 * a 3D venue would be caught here instead of being counted as coverage.
 */
test('all catalogue destinations load a real explorable venue', async ({ page, request }) => {
  test.setTimeout(300000)
  const email = `venue-coverage-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  expect(registration.status()).toBe(201)
  const token = (await registration.json()).access_token
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)

  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))

  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible()
  await page.getByRole('button', { name: 'Explore' }).click()

  const enterButtons = page.getByRole('button', { name: 'Enter 3D venue' })
  const total = await enterButtons.count()
  expect(total).toBeGreaterThanOrEqual(24)

  const visited = new Set<string>()
  for (let index = 0; index < total; index += 1) {
    await page.getByRole('button', { name: 'Enter 3D venue' }).nth(index).click()
    const venue = page.getByRole('dialog', { name: /venue$/ })
    await expect(venue).toBeVisible({ timeout: 30000 })
    const venueId = await venue.getAttribute('data-venue-id')
    expect(venueId, `destination ${index} must have a venue id`).toBeTruthy()
    expect(visited.has(venueId!), `venue ${venueId} must not be reported twice`).toBe(false)
    visited.add(venueId!)
    await expect(page.getByTestId('venue-canvas')).toBeVisible()
    await expect(page.getByRole('status', { name: 'Venue performance' })).toContainText('fps', { timeout: 30000 })
    await expect(venue).toHaveAttribute('data-luna', 'present')
    await page.getByRole('button', { name: 'Leave venue' }).click()
    await expect(venue).toBeHidden()
  }

  expect(visited.size).toBe(total)
  expect(pageErrors).toEqual([])
})
