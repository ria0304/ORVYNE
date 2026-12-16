import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * One resident, one continuous session: enter the living Lane, keep the
 * starter home, wear a saved look at the mirror, buy from the shop, open
 * the TryOn fitting room (honest preview wording, no fake photoreal claim),
 * open VELARIS jewellery, drive and park the cruiser, then visit a city
 * destination — without reloading or remounting the world.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

interface Hooks {
  __oryPlayer: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }; yaw: number }
  __oryPlace?: string | null
}

async function register(request: APIRequestContext): Promise<string> {
  const email = `full-journey-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Full Journey' },
  })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token as string
}

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer
    player.position.set(px, 0, pz)
    player.yaw = 0
  },
  [x, z],
)

async function closeDrawer(page: Page): Promise<void> {
  await page.locator('.ory-drawer header button[aria-label="Close"]').click()
  await expect(page.locator('.ory-drawer')).toBeHidden()
}

test.describe.configure({ timeout: 240_000 })

test('complete player journey: home, style, shop, fitting, jewellery, drive and destination', async ({ page, request }) => {
  const token = await register(request)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))

  await openSignedIn(page, token)
  await enterWorld(page)
  await expect(page.getByLabel('ORVYNE game menu')).toBeVisible()

  // Home Build: starter home renders and saves back to the server.
  await page.getByRole('button', { name: /Home Build/ }).first().click()
  await expect(page.locator('.ory-plan-svg')).toBeVisible({ timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Your lot — \d+ Orvyne Lane/)
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Home saved/, { timeout: 20000 })
  await closeDrawer(page)

  // Mirror: wear a starter look; the canonical outfit saves to the gateway.
  await setPlayer(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 20000 })
  await page.keyboard.press('KeyE')
  const mirror = page.getByRole('complementary', { name: 'The mirror' })
  await expect(mirror).toContainText(/Choose the look/, { timeout: 15000 })
  await mirror.getByRole('button', { name: /Warm Lane/ }).click()
  await mirror.getByRole('button', { name: 'Wear this look' }).click()
  await expect(mirror).toBeHidden({ timeout: 15000 })
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: auth(token) })
    const body = await res.json() as { items?: unknown[] }
    return body.items?.length ?? 0
  }, { timeout: 15000 }).toBeGreaterThan(0)

  // Shop & inventory: buy a piece and see the server wallet/ownership.
  await page.getByRole('button', { name: 'Shop & Inventory' }).click()
  const shop = page.getByRole('complementary', { name: 'Shop & inventory' })
  await expect(shop).toBeVisible()
  const tee = shop.locator('article.ory-shop-card').filter({ has: page.getByRole('heading', { name: 'Thread tee', exact: true }) })
  await tee.getByRole('button', { name: 'Buy' }).click()
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth(token) })
    const wallet = (await res.json()).wallet as { owned: Record<string, number> }
    return wallet.owned['mall-denim-2'] ?? 0
  }, { timeout: 20000 }).toBe(1)
  await closeDrawer(page)

  // Fitting room: honest virtual fitting copy, previews never save.
  await page.getByRole('button', { name: 'Fitting Room' }).click()
  const fitting = page.getByRole('complementary', { name: 'Fitting room' })
  await expect(fitting).toBeVisible()
  await expect(fitting.locator('.ory-tryon-panel')).toContainText(/Virtual fitting \(TryOn\)/)
  await expect(fitting.locator('.ory-tryon-panel')).toContainText('previews never save')
  await closeDrawer(page)

  // VELARIS jewellery workshop opens inside the world.
  await page.getByRole('button', { name: 'Jewellery', exact: true }).click()
  const jewellery = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(jewellery).toBeVisible()
  await expect(jewellery).toContainText('Design workshop')
  await closeDrawer(page)

  // Drive the parked cruiser and park it again, in the same live session.
  await setPlayer(page, 3.4, -4.5)
  const prompt = page.locator('.ory-interact')
  await expect(prompt).toContainText('Drive the car', { timeout: 20000 })
  await prompt.click()
  await expect(prompt).toContainText('Park the car', { timeout: 15000 })
  const before = await page.evaluate(() => {
    const p = (globalThis as unknown as Hooks).__oryPlayer.position
    return { x: p.x, z: p.z }
  })
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1000)
  await page.keyboard.up('KeyW')
  const after = await page.evaluate(() => {
    const p = (globalThis as unknown as Hooks).__oryPlayer.position
    return { x: p.x, z: p.z }
  })
  expect(Math.hypot(after.x - before.x, after.z - before.z)).toBeGreaterThan(0.5)
  await page.keyboard.press('KeyE')
  await expect(prompt).toContainText('Drive the car', { timeout: 15000 })

  // Visit a city destination through the Map drawer; world stays mounted.
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  const row = page.locator('.ory-codex-item').filter({ hasText: 'Luxury Shopping Avenue' })
  await expect(row).toHaveCount(1)
  await row.getByRole('button', { name: 'Visit' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to Luxury Shopping Avenue', { timeout: 20000 })
  await expect.poll(() => page.evaluate(
    () => (globalThis as unknown as Hooks).__oryPlace ?? null,
  )).toBe('luxury-shopping-avenue')

  expect(errors, errors.join('\n')).toEqual([])
})
