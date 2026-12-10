import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `luna-companion-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Luna Companion' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openSignedIn(page: Page, token: string) {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/batisse')
}

const companion = async (request: APIRequestContext, token: string) => {
  const response = await request.get(`${GATEWAY}/api/luna/companion`, { headers: { Authorization: `Bearer ${token}` } })
  expect(response.status()).toBe(200)
  return response.json()
}

test('Luna appearance can be customised in the home studio and persists', async ({ page, request }) => {
  const token = await createAccount(request)
  await openSignedIn(page, token)

  const themes = page.getByRole('group', { name: 'Luna theme' })
  await expect(themes).toBeVisible({ timeout: 30000 })
  await themes.getByRole('button', { name: 'Aurora', exact: true }).click()
  await expect(themes.getByRole('button', { name: 'Aurora', exact: true })).toHaveAttribute('aria-pressed', 'true')

  const accessories = page.getByRole('group', { name: 'Luna accessory' })
  await accessories.getByRole('button', { name: 'halo', exact: true }).click()
  await expect(accessories.getByRole('button', { name: 'halo', exact: true })).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', { name: 'Shell colour #3d6755' }).click()

  await expect.poll(async () => {
    const saved = await companion(request, token)
    return `${saved.theme}:${saved.accessory}:${saved.shell_color}`
  }).toBe('aurora:halo:#3d6755')

  await page.reload()
  await expect(page.getByRole('group', { name: 'Luna theme' }).getByRole('button', { name: 'Aurora', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('group', { name: 'Luna accessory' }).getByRole('button', { name: 'halo', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Shell colour #3d6755' })).toHaveAttribute('aria-pressed', 'true')
})

test('a failed appearance save rolls back and says so', async ({ page, request }) => {
  const token = await createAccount(request)
  await openSignedIn(page, token)
  const themes = page.getByRole('group', { name: 'Luna theme' })
  await expect(themes).toBeVisible({ timeout: 30000 })

  await page.route('**/api/luna/companion', async route => {
    if (route.request().method() === 'PUT') {
      await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'storage offline' }) })
    } else {
      await route.continue()
    }
  })
  await themes.getByRole('button', { name: 'Ember', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'could not be saved' })).toBeVisible()
  await expect(themes.getByRole('button', { name: 'Ember', exact: true })).toHaveAttribute('aria-pressed', 'false')
  await expect(themes.getByRole('button', { name: 'Companion', exact: true })).toHaveAttribute('aria-pressed', 'true')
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
