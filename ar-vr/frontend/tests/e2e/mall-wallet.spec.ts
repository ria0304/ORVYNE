import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

/**
 * End-to-end mall purchase against the live gateway. Setup uses the real gateway
 * APIs (register, upload plan, place the player at a shop door); the purchase
 * itself is made through the shop UI so the server wallet is exercised too.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const email = `mall-wallet-${Date.now()}@example.com`
const password = 'correct-horse-1'

test('buying mall goods debits the server wallet and persists across a reload', async ({ page }) => {
  const registered = await page.request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: 'Mall Wallet E2E' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string
  const auth = { Authorization: `Bearer ${token}` }

  const upload = await page.request.post(`${GATEWAY}/api/batisse/upload`, {
    headers: auth,
    multipart: {
      file: { name: 'plan.png', mimeType: 'image/png', buffer: readFileSync(PLAN) },
    },
  })
  expect(upload.ok()).toBe(true)
  const uploaded = await upload.json()
  if (!uploaded.ready_for_3d) {
    const scaled = await page.request.post(`${GATEWAY}/api/batisse/scale-from-longest-wall`, {
      headers: auth,
      data: { length: 10, unit: 'm' },
    })
    expect(scaled.ok()).toBe(true)
  }

  const moved = await page.request.put(`${GATEWAY}/api/navigation/state`, {
    headers: auth,
    data: {
      position: { x: -10.5, y: 0, z: 82.5 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      room_id: null,
    },
  })
  expect(moved.ok()).toBe(true)

  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible({ timeout: 30000 })
  // Wait for loadHome + restorePosition to finish before entering walk mode, or the
  // walk-mode autosave can overwrite the seeded mall position with the home spawn.
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Walk inside' }).click()

  const canvas = page.locator('canvas').first()
  await expect(canvas).toBeVisible()
  await expect(page.getByTestId('journey-bar')).toBeVisible({ timeout: 30000 })
  await canvas.hover()

  await page.waitForTimeout(1000)

  const shop = page.getByTestId('mall-shop')
  for (let attempt = 0; attempt < 10 && !(await shop.isVisible().catch(() => false)); attempt += 1) {
    await page.keyboard.press('KeyE')
    await page.waitForTimeout(1000)
  }
  await expect(shop).toBeVisible({ timeout: 15000 })
  await expect(page.getByTestId('mall-credits')).toContainText('500')

  await page.getByRole('button', { name: 'Add Fern in pot to cart' }).click()
  await expect(page.getByTestId('mall-cart')).toContainText('Fern in pot')
  await page.getByRole('button', { name: 'Pay with credits' }).click()
  await expect(page.getByTestId('mall-message')).toContainText('Paid 18 credits.', { timeout: 15000 })
  await expect(page.getByTestId('mall-credits')).toContainText('482')

  const walletResponse = await page.request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth })
  expect(walletResponse.ok()).toBe(true)
  const wallet = (await walletResponse.json()).wallet
  expect(wallet.credits).toBe(482)
  expect(wallet.stock['mall-flora-0']).toBe(9)
  expect(wallet.owned['mall-flora-0']).toBe(1)

  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByTestId('journey-bar')).toBeVisible({ timeout: 30000 })
  await canvas.hover()
  for (let attempt = 0; attempt < 10 && !(await shop.isVisible().catch(() => false)); attempt += 1) {
    await page.keyboard.press('KeyE')
    await page.waitForTimeout(1000)
  }
  await expect(shop).toBeVisible({ timeout: 15000 })
  await expect(page.getByTestId('mall-credits')).toContainText('482', { timeout: 15000 })
  await page.screenshot({ path: 'test-results/mall-wallet-purchase.png' })
})
