import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/**
 * End-to-end mall purchases against the live gateway. Setup uses the real gateway
 * APIs (register, upload plan, place the player at a shop door); the purchases
 * themselves are made through the shop UI so the server wallet is exercised too.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const password = 'correct-horse-1'

test.describe.configure({ timeout: 240_000 })

async function seedShopper(page: Page, position: { x: number; z: number }) {
  const email = `mall-wallet-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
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
      position: { x: position.x, y: 0, z: position.z },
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
  return { auth }
}

async function openShop(page: Page) {
  const shop = page.getByTestId('mall-shop')
  for (let attempt = 0; attempt < 10 && !(await shop.isVisible().catch(() => false)); attempt += 1) {
    await page.keyboard.press('KeyE')
    await page.waitForTimeout(1000)
  }
  await expect(shop).toBeVisible({ timeout: 15000 })
  return shop
}

test('buying mall goods debits the server wallet', async ({ page }) => {
  const { auth } = await seedShopper(page, { x: -10.5, z: 82.5 })
  await openShop(page)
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

  await page.screenshot({ path: 'test-results/mall-wallet-purchase.png' })
})

test('buying two units from another shop keeps stock and quantity server-side', async ({ page }) => {
  const { auth } = await seedShopper(page, { x: -10.5, z: 72.5 })
  await openShop(page)
  await expect(page.getByTestId('mall-shop')).toHaveAttribute('data-store', 'mall-sneak')
  await expect(page.getByTestId('mall-credits')).toContainText('500')

  await page.getByRole('button', { name: 'Add Stride runner to cart' }).click()
  await page.getByRole('button', { name: 'Add Stride runner to cart' }).click()
  await expect(page.getByTestId('mall-cart')).toContainText('Stride runner × 2')
  await page.getByRole('button', { name: 'Pay with credits' }).click()
  await expect(page.getByTestId('mall-message')).toContainText('Paid 170 credits.', { timeout: 15000 })
  await expect(page.getByTestId('mall-credits')).toContainText('330')

  const walletResponse = await page.request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth })
  expect(walletResponse.ok()).toBe(true)
  const wallet = (await walletResponse.json()).wallet
  expect(wallet.credits).toBe(330)
  expect(wallet.stock['mall-sneak-0']).toBe(4)
  expect(wallet.owned['mall-sneak-0']).toBe(2)
})
