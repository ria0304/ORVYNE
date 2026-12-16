import { expect, test, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * End-to-end mall purchases against the live gateway (current shell):
 * accounts are seeded via the gateway API, purchases are made through
 * the Shop & Inventory drawer (ShopPanel, one piece at a time) so the
 * server wallet/stock/ledger are exercised too. Wallet assertions are
 * relative to the pre-purchase balance (new-account starting credits
 * are the gateway's business, not this test's). Quantity-2 checkout
 * behaviour is covered at API level by backend pytest
 * (tests/test_mall_wallet.py); the drawer deliberately buys one piece
 * at a time. The pre-redesign mall-interior testids (mall-shop/cart/
 * history/chat) no longer exist; presence between shoppers is asserted
 * via remote rigs in the shared street scope (socket-level presence
 * incl. mall scope is covered by presence.spec.ts).
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

test.describe.configure({ timeout: 240_000 })

async function seedShopper(page: Page, name = 'Mall Wallet E2E') {
  const email = `mall-wallet-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await page.request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string
  const auth = { Authorization: `Bearer ${token}` }
  await openSignedIn(page, token)
  await enterWorld(page)
  return { auth, token }
}

async function openShop(page: Page) {
  await page.getByRole('button', { name: 'Shop & Inventory' }).click()
  const shop = page.getByRole('complementary', { name: 'Shop & inventory' })
  await expect(shop).toBeVisible()
  return shop
}

const walletOf = async (page: Page, auth: Record<string, string>) =>
  (await (await page.request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth })).json()).wallet as {
    credits: number
    stock: Record<string, number>
    owned: Record<string, number>
  }

async function buyProduct(page: Page, shop: ReturnType<typeof page.getByRole>, name: string) {
  const card = shop.locator('article.ory-shop-card').filter({ has: page.getByRole('heading', { name, exact: true }) })
  await expect(card).toBeVisible()
  await card.getByRole('button', { name: 'Buy' }).click()
}

test('buying mall goods debits the server wallet', async ({ page }) => {
  const { auth } = await seedShopper(page)
  const before = await walletOf(page, auth)
  const shop = await openShop(page)
  await expect(shop.locator('.ory-wallet-big strong')).toContainText(String(before.credits))

  await buyProduct(page, shop, 'Fern in pot')
  await expect.poll(async () => (await walletOf(page, auth)).owned['mall-flora-0'] ?? 0, { timeout: 20000 }).toBe(1)

  const wallet = await walletOf(page, auth)
  expect(wallet.credits).toBe(before.credits - 18)
  expect(wallet.stock['mall-flora-0']).toBe(before.stock['mall-flora-0'] - 1)
  expect(wallet.owned['mall-flora-0']).toBe(1)
  await expect(shop.locator('.ory-wallet-big strong')).toContainText(String(before.credits - 18))

  const ledgerResponse = await page.request.get(`${GATEWAY}/api/mall/transactions`, { headers: auth })
  expect(ledgerResponse.ok()).toBe(true)
  const ledger = await ledgerResponse.json()
  expect(ledger.pagination.total).toBe(2)
  expect(ledger.transactions[0]).toMatchObject({ type: 'purchase', amount: -18, balance_after: before.credits - 18 })

  const ordersResponse = await page.request.get(`${GATEWAY}/api/mall/purchases`, { headers: auth })
  expect(ordersResponse.ok()).toBe(true)
  const orders = await ordersResponse.json()
  expect(orders.pagination.total).toBe(1)
  expect(orders.purchases[0].total).toBe(18)
  expect(orders.purchases[0].lines[0]).toMatchObject({ product_id: 'mall-flora-0', name: 'Fern in pot', qty: 1, unit_price: 18 })
})

test('buying from another shop keeps stock and quantity server-side', async ({ page }) => {
  const { auth } = await seedShopper(page)
  const before = await walletOf(page, auth)
  const shop = await openShop(page)

  await buyProduct(page, shop, 'Stride runner')
  await expect.poll(async () => (await walletOf(page, auth)).owned['mall-sneak-0'] ?? 0, { timeout: 20000 }).toBe(1)

  const wallet = await walletOf(page, auth)
  expect(wallet.credits).toBe(before.credits - 85)
  expect(wallet.stock['mall-sneak-0']).toBe(before.stock['mall-sneak-0'] - 1)
  expect(wallet.owned['mall-sneak-0']).toBe(1)
})

test('two shoppers keep separate wallets, stock and purchase history', async ({ browser }) => {
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  try {
    const alice = await aliceContext.newPage()
    const { auth: aliceAuth } = await seedShopper(alice, 'Mall Alice')
    const aliceBefore = await walletOf(alice, aliceAuth)
    const aliceShop = await openShop(alice)
    await buyProduct(alice, aliceShop, 'Fern in pot')
    await expect.poll(async () => (await walletOf(alice, aliceAuth)).owned['mall-flora-0'] ?? 0, { timeout: 20000 }).toBe(1)

    const bob = await bobContext.newPage()
    const { auth: bobAuth } = await seedShopper(bob, 'Mall Bob')
    await openShop(bob)

    const [aliceWallet, bobWallet] = await Promise.all([walletOf(alice, aliceAuth), walletOf(bob, bobAuth)])
    expect(aliceWallet.credits).toBe(aliceBefore.credits - 18)
    expect(aliceWallet.owned['mall-flora-0']).toBe(1)
    expect(bobWallet.credits).toBe(aliceBefore.credits)
    expect(bobWallet.owned['mall-flora-0']).toBeUndefined()
    expect(bobWallet.stock['mall-flora-0']).toBe(aliceBefore.stock['mall-flora-0'])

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

test('two shoppers in the same street scope see each other', async ({ browser }) => {
  const aliceContext = await browser.newContext()
  const bobContext = await browser.newContext()
  try {
    const alice = await aliceContext.newPage()
    await seedShopper(alice, 'Mall Alice')
    const bob = await bobContext.newPage()
    await seedShopper(bob, 'Mall Bob')

    // Same street spot: each scene must render the other's remote rig.
    for (const page of [alice, bob]) {
      await page.evaluate(() => {
        const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } } }
        win.__oryPlayer.position.set(0, 0, -2)
      })
    }
    const remoteRigCount = (page: Page) => page.evaluate(() => {
      const win = globalThis as unknown as { __oryScene?: { getObjectByName: (n: string) => { children: Array<{ name: string }> } | undefined } }
      const group = win.__oryScene?.getObjectByName('remote-players')
      return (group?.children ?? []).filter(child => !child.name.startsWith('remote-luna:') && !child.name.startsWith('remote-pet:')).length
    })
    await expect.poll(() => remoteRigCount(alice), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
    await expect.poll(() => remoteRigCount(bob), { timeout: 30000 }).toBeGreaterThanOrEqual(1)
  } finally {
    await aliceContext.close()
    await bobContext.close()
  }
})
