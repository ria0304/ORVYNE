import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Luna appearance (current shell): Dress Luna section of the Luna drawer.
 * Themes bundle shell/eye/accent colours (no per-colour swatches), the
 * selected theme/accessory is marked with the `active` class, and
 * accessories are bond-gated — a fresh account (bond 1) can pick Plain or
 * Antenna; Halo unlocks at bond 3. Failed saves surface an alert and
 * leave the previous selection untouched (state only updates on success).
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `luna-companion-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Luna Companion' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openLuna(page: Page, token: string) {
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Luna' }).click()
  const themes = page.getByLabel('Luna themes')
  await expect(themes).toBeVisible({ timeout: 30000 })
  return themes
}

const companion = async (request: APIRequestContext, token: string) => {
  const response = await request.get(`${GATEWAY}/api/luna/companion`, { headers: { Authorization: `Bearer ${token}` } })
  expect(response.status()).toBe(200)
  return response.json()
}

test('Luna appearance can be customised in the Luna drawer and persists', async ({ page, request }) => {
  const token = await createAccount(request)
  const themes = await openLuna(page, token)

  await themes.getByRole('button', { name: 'Aurora', exact: true }).click()
  await expect(themes.getByRole('button', { name: 'Aurora', exact: true })).toHaveClass(/active/)

  const accessories = page.getByLabel('Luna accessories')
  await accessories.getByRole('button', { name: 'Antenna', exact: true }).click()
  await expect.poll(async () => {
    const saved = await companion(request, token)
    return `${saved.theme}:${saved.accessory}`
  }).toBe('aurora:antenna')

  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Luna' }).click()
  await expect(page.getByLabel('Luna themes').getByRole('button', { name: 'Aurora', exact: true })).toHaveClass(/active/)
  await expect(page.getByLabel('Luna accessories').getByRole('button', { name: 'Antenna', exact: true })).toHaveClass(/active/)
})

test('a failed appearance save rolls back and says so', async ({ page, request }) => {
  const token = await createAccount(request)
  const themes = await openLuna(page, token)

  await page.route('**/api/luna/companion', async route => {
    if (route.request().method() === 'PUT') {
      await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'storage offline' }) })
    } else {
      await route.continue()
    }
  })
  await themes.getByRole('button', { name: 'Ember', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('storage offline')
  await expect(themes.getByRole('button', { name: 'Ember', exact: true })).not.toHaveClass(/active/)
  await expect(themes.getByRole('button', { name: 'Companion', exact: true })).toHaveClass(/active/)
})

test('each account has its own Luna', async ({ request }) => {
  const a = await createAccount(request)
  const b = await createAccount(request)
  const put = await request.put(`${GATEWAY}/api/luna/companion`, {
    headers: { Authorization: `Bearer ${a}` },
    data: { name: 'Astra', theme: 'midnight' },
  })
  expect(put.status()).toBe(200)
  expect((await put.json()).name).toBe('Astra')

  const bLuna = await companion(request, b)
  expect(bLuna.name).toBe('Luna')
  expect(bLuna.theme).toBe('companion')
  expect(bLuna.user_id).not.toBe((await companion(request, a)).user_id)
})
