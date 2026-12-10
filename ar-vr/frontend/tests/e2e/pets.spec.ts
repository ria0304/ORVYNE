import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `pets-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Pet Owner' },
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

test('adopting, caring for and reloading a pet', async ({ page, request }) => {
  const token = await createAccount(request)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await openSignedIn(page, token)
  await enterWorld(page)

  await page.getByRole('button', { name: 'Open pets' }).click()
  const panel = page.getByRole('dialog', { name: 'Pets' })
  await expect(panel).toBeVisible()

  await panel.getByRole('button', { name: /Dog/ }).click()
  await panel.getByLabel('New pet name').fill('Biscuit')
  await panel.getByRole('button', { name: 'Adopt', exact: true }).click()

  const card = panel.getByRole('region', { name: 'Pet Biscuit' })
  await expect(card).toBeVisible()
  await expect(card.getByRole('progressbar', { name: 'Biscuit Fed' })).toBeVisible()

  await card.getByRole('button', { name: 'Feed Biscuit' }).click()
  await expect(card.getByRole('button', { name: /^Feed Biscuit/ })).toBeDisabled()

  // Close the panel so the 3D world resumes with the pet entity in the scene.
  await page.keyboard.press('Escape')
  await page.waitForTimeout(1200)
  expect(errors).toEqual([])

  await expect.poll(async () => {
    const response = await request.get(`${GATEWAY}/api/pets`, { headers: { Authorization: `Bearer ${token}` } })
    const body = await response.json()
    return body.pets?.[0]?.name
  }).toBe('Biscuit')

  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Open pets' }).click()
  await expect(page.getByRole('region', { name: 'Pet Biscuit' })).toBeVisible()
  await expect(page.getByRole('dialog', { name: 'Pets' }).getByRole('progressbar', { name: 'Biscuit Fed' })).toBeVisible()
})

test('a second account never sees the first account\'s pet', async ({ page, request }) => {
  const first = await createAccount(request)
  await openSignedIn(page, first)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Open pets' }).click()
  const panel = page.getByRole('dialog', { name: 'Pets' })
  await panel.getByLabel('New pet name').fill('Mochi')
  await panel.getByRole('button', { name: 'Adopt', exact: true }).click()
  await expect(panel.getByRole('region', { name: 'Pet Mochi' })).toBeVisible()

  const second = await createAccount(request)
  const response = await request.get(`${GATEWAY}/api/pets`, { headers: { Authorization: `Bearer ${second}` } })
  const body = await response.json()
  expect(body.pets).toEqual([])
})
