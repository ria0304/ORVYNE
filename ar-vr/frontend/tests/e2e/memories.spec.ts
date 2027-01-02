import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `memories-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Memory User' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

// Entry uses the shared current-shell helper (title -> Continue/avatar ->
// Step inside); product assertions below are unchanged.

test('the personal timeline records real actions, filters and favourites', async ({ page, request }) => {
  const token = await createAccount(request)
  const auth = { Authorization: `Bearer ${token}` }
  const due = new Date(Date.now() + 10 * 60_000).toISOString()
  expect((await request.post(`${GATEWAY}/api/luna/reminders`, { headers: auth, data: { text: 'stretch', due_at: due } })).status()).toBe(201)
  expect((await request.post(`${GATEWAY}/api/pets/adopt`, { headers: auth, data: { species: 'cat', name: 'Mochi' } })).status()).toBe(201)

  await openSignedIn(page, token)
  await enterWorld(page)
  // Current shell: the timeline lives in the Memories drawer.
  await page.getByRole('button', { name: 'Memories' }).click()
  const panel = page.getByRole('complementary', { name: 'Memories' })
  await expect(panel).toBeVisible()

  const today = panel.getByRole('region', { name: 'Today' })
  await expect(today.getByText('Reminder: stretch')).toBeVisible()
  await expect(today.getByText('Mochi joined your home')).toBeVisible()

  await panel.getByRole('button', { name: /Pets/ }).click()
  await expect(today.getByText('Mochi joined your home')).toBeVisible()
  await expect(today.getByText('Reminder: stretch')).toHaveCount(0)

  await today.getByRole('button', { name: 'Favourite Mochi joined your home' }).click()
  const favourites = panel.getByRole('region', { name: 'Favourite memories' })
  await expect(favourites.getByText('Mochi joined your home')).toBeVisible()

  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Memories' }).click()
  await expect(page.getByRole('region', { name: 'Favourite memories' }).getByText('Mochi joined your home')).toBeVisible()
})
