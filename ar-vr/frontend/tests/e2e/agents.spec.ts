import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `agents-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Agent User' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openSignedIn(page: Page, token: string) {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/batisse')
}

async function enterWorld(page: Page) {
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
}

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
  await page.getByRole('button', { name: 'Open agents' }).click()
  const panel = page.getByRole('dialog', { name: 'Personal agents' })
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
