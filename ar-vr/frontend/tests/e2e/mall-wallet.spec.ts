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

async function seedShopper(page: Page, position: { x: number; z: number }, name = 'Mall Wallet E2E') {
  const email = `mall-wallet-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await page.request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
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
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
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

  await expect(page.getByRole('button', { name: 'Add Fern in pot to cart' })).toBeVisible({ timeout: 15000 })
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

  const ledgerResponse = await page.request.get(`${GATEWAY}/api/mall/transactions`, { headers: auth })
  expect(ledgerResponse.ok()).toBe(true)
  const ledger = await ledgerResponse.json()
  expect(ledger.pagination.total).toBe(2)
  expect(ledger.transactions[0]).toMatchObject({ type: 'purchase', amount: -18, balance_after: 482 })

  const ordersResponse = await page.request.get(`${GATEWAY}/api/mall/purchases`, { headers: auth })
  expect(ordersResponse.ok()).toBe(true)
  const orders = await ordersResponse.json()
  expect(orders.pagination.total).toBe(1)
  expect(orders.purchases[0].total).toBe(18)
  expect(orders.purchases[0].lines[0]).toMatchObject({ product_id: 'mall-flora-0', name: 'Fern in pot', qty: 1, unit_price: 18 })

  await expect(page.getByTestId('mall-history')).toBeVisible({ timeout: 15000 })
  await page.getByText('Recent purchases and credit ledger').click()
  await expect(page.getByTestId('mall-history')).toContainText('Fern in pot')
  await expect(page.getByTestId('mall-history')).toContainText('482')

  await page.screenshot({ path: 'test-results/mall-wallet-purchase.png' })
})

test('buying two units from another shop keeps stock and quantity server-side', async ({ page }) => {
  const { auth } = await seedShopper(page, { x: -10.5, z: 72.5 })
  await openShop(page)
  await expect(page.getByTestId('mall-shop')).toHaveAttribute('data-store', 'mall-sneak')
  await expect(page.getByTestId('mall-credits')).toContainText('500')

  await expect(page.getByRole('button', { name: 'Add Stride runner to cart' })).toBeVisible({ timeout: 15000 })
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


test('two shoppers keep separate wallets, stock and purchase history', async ({ browser }) => {
  const webBase = process.env.E2E_WEB ?? 'http://127.0.0.1:5173'
  const aliceContext = await browser.newContext({ baseURL: webBase })
  const bobContext = await browser.newContext({ baseURL: webBase })
  try {
    const alice = await aliceContext.newPage()
    const { auth: aliceAuth } = await seedShopper(alice, { x: -10.5, z: 82.5 })
    await openShop(alice)
    await alice.getByRole('button', { name: 'Add Fern in pot to cart' }).click()
    await alice.getByRole('button', { name: 'Pay with credits' }).click()
    await expect(alice.getByTestId('mall-message')).toContainText('Paid 18 credits.', { timeout: 15000 })
    await expect(alice.getByTestId('mall-credits')).toContainText('482')

    const bob = await bobContext.newPage()
    const { auth: bobAuth } = await seedShopper(bob, { x: -10.5, z: 82.5 })
    await openShop(bob)
    await expect(bob.getByTestId('mall-credits')).toContainText('500')

    const [aliceWalletResponse, bobWalletResponse] = await Promise.all([
      alice.request.get(`${GATEWAY}/api/mall/wallet`, { headers: aliceAuth }),
      bob.request.get(`${GATEWAY}/api/mall/wallet`, { headers: bobAuth }),
    ])
    expect(aliceWalletResponse.ok()).toBe(true)
    expect(bobWalletResponse.ok()).toBe(true)
    const aliceWallet = (await aliceWalletResponse.json()).wallet
    const bobWallet = (await bobWalletResponse.json()).wallet
    expect(aliceWallet.credits).toBe(482)
    expect(aliceWallet.owned['mall-flora-0']).toBe(1)
    expect(bobWallet.credits).toBe(500)
    expect(bobWallet.owned['mall-flora-0']).toBeUndefined()
    expect(bobWallet.stock['mall-flora-0']).toBe(10)

    const [aliceOrdersResponse, bobOrdersResponse] = await Promise.all([
      alice.request.get(`${GATEWAY}/api/mall/purchases`, { headers: aliceAuth }),
      bob.request.get(`${GATEWAY}/api/mall/purchases`, { headers: bobAuth }),
    ])
    expect((await aliceOrdersResponse.json()).pagination.total).toBe(1)
    expect((await bobOrdersResponse.json()).pagination.total).toBe(0)
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})


test('two shoppers in the mall see presence and exchange chat and emotes', async ({ browser }) => {
  const webBase = process.env.E2E_WEB ?? 'http://127.0.0.1:5173'
  const aliceContext = await browser.newContext({ baseURL: webBase })
  const bobContext = await browser.newContext({ baseURL: webBase })
  try {
    const alice = await aliceContext.newPage()
    await seedShopper(alice, { x: -10.5, z: 82.5 }, 'Mall Alice')
    await expect(alice.getByTestId('mall-level')).toBeVisible({ timeout: 30000 })

    const bob = await bobContext.newPage()
    await seedShopper(bob, { x: -8.5, z: 82.5 }, 'Mall Bob')
    await expect(bob.getByTestId('mall-level')).toBeVisible({ timeout: 30000 })

    // The mall presence scope is shared with other browser sessions, so assert
    // that each shopper sees at least the other one instead of an absolute 1.
    const neighbourCount = async (page: typeof alice) =>
      Number(/(\d+)/.exec(await page.getByTestId('presence-count').innerText())?.[1] ?? 0)
    await expect.poll(() => neighbourCount(alice), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
    await expect.poll(() => neighbourCount(bob), { timeout: 30000 }).toBeGreaterThanOrEqual(1)

    await alice.getByTestId('mall-chat').locator('summary').click()
    await bob.getByTestId('mall-chat').locator('summary').click()

    await alice.getByRole('textbox', { name: 'Message nearby shoppers' }).fill('Hello from Alice')
    await alice.getByRole('textbox', { name: 'Message nearby shoppers' }).press('Enter')
    await expect(bob.getByTestId('mall-chat-messages')).toContainText('Mall Alice')
    await expect(bob.getByTestId('mall-chat-messages')).toContainText('Hello from Alice')
    await expect(alice.getByTestId('mall-chat-messages')).toContainText('Hello from Alice')

    await bob.getByRole('button', { name: 'Emote: Wave' }).click()
    await expect(alice.getByTestId('mall-chat-messages')).toContainText('Mall Bob waves')

    const socialText = await alice.getByTestId('mall-chat-messages').innerText()
    expect(socialText).not.toContain('@')
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
