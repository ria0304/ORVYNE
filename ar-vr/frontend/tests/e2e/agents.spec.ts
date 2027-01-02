import { expect, test, type APIRequestContext } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `agents-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Agent User' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

// Entry uses the shared current-shell helper (title → Continue/avatar →
// Step inside); the product assertions on agent briefs below are unchanged.

test('agents produce authorised briefs from the user\'s own data', async ({ page, request }) => {
  const token = await createAccount(request)
  const due = new Date(Date.now() + 15 * 60_000).toISOString()
  const created = await request.post(`${GATEWAY}/api/luna/reminders`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { text: 'stretch', due_at: due },
  })
  expect(created.status()).toBe(201)

  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))

  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Agents' }).click()
  const panel = page.getByLabel('Personal agents')
  await expect(panel).toBeVisible()

  const organiser = panel.getByRole('region', { name: 'Organisation agent' })
  await organiser.getByRole('button', { name: 'Ask Organisation agent' }).click()
  await expect(organiser.getByRole('list', { name: 'Organisation agent highlights' })).toContainText('1 pending reminder')
  await expect(organiser.getByRole('list', { name: 'Organisation agent highlights' })).toContainText('stretch')

  const architecture = panel.getByRole('region', { name: 'Architecture agent' })
  await architecture.getByRole('button', { name: 'Ask Architecture agent' }).click()
  await expect(architecture.getByRole('list', { name: 'Architecture agent highlights' })).toContainText('You are in')

  expect(errors).toEqual([])
})
