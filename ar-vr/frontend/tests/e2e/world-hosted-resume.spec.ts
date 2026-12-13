import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('hosted venue resumes inside the city world at its street entrance cell', async ({ page, request }) => {
  const email = `hosted-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Hosted Check' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string

  // Seed the persisted world session exactly as a previous street entry
  // would leave it: inside the museum, with a city snapshot to return to.
  const session = {
    version: 1,
    mode: 'destination',
    destination: { id: 'orvyne-museum', name: 'ORVYNE Museum', category: 'cultural', indoor: true, enteredAt: Date.now() },
    city: { position: [24, 0, 0], yaw: 0, vehicle: null },
    home: null,
    avatar: null,
    companion: null,
    venue: { destinationId: 'orvyne-museum', position: [2, 0, 4], yaw: 0 },
    updatedAt: Date.now(),
  }
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.addInitScript((value: string) => localStorage.setItem('orvyne:world-session', value), JSON.stringify(session))

  await page.goto('/')
  // The hosted layer mounts the real interior over the still-running city.
  const venue = page.getByRole('dialog', { name: /venue$/ })
  await expect(venue).toBeVisible({ timeout: 60000 })
  await expect(page.getByTestId('venue-canvas')).toBeVisible()
  await expect(venue).toHaveAttribute('data-venue-id', 'orvyne-museum')
  await expect(venue).toHaveAttribute('data-embedded', 'true')

  // Leaving returns to the streets (city snapshot restored, session cleared).
  await venue.getByRole('button', { name: 'Leave venue' }).click()
  await expect(venue).toBeHidden({ timeout: 30000 })
  const cleared = await page.evaluate(() => {
    const raw = localStorage.getItem('orvyne:world-session')
    return raw ? (JSON.parse(raw) as { mode?: string }).mode : null
  })
  expect(cleared).toBe('city')
})
