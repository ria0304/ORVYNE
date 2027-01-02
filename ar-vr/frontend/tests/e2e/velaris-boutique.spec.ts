import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * VELARIS boutique leg (Task 5): inspect a catalogue piece in the
 * Jewellery drawer, buy it with ORV (server wallet debited exactly
 * once), then wear it onto the shared avatar's jewellery slot — the
 * same canonical outfit record every other surface reads.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('buying a catalogue piece debits the wallet once and wearing it lands on the shared avatar', async ({ page, request }) => {
  test.setTimeout(240000)
  const email = `velaris-boutique-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Boutique Tester' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string
  const auth = { Authorization: `Bearer ${token}` }
  const walletBefore = (await (await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth })).json()).wallet as { credits: number }

  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Jewellery' }).click()
  const panel = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(panel).toBeVisible()

  const card = panel.locator('article.ory-shop-card').first()
  await expect(card).toBeVisible({ timeout: 30000 })
  const pieceName = await card.getByRole('heading').innerText()
  const priceText = await card.locator('.ory-shop-buy strong').innerText()
  const price = Number(priceText.replace(/[^\d]/g, ''))
  expect(price).toBeGreaterThan(0)

  await card.getByRole('button', { name: 'Buy' }).click()
  await expect.poll(async () => {
    const wallet = (await (await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth })).json()).wallet as { credits: number }
    return wallet.credits
  }, { timeout: 20000 }).toBe(walletBefore.credits - price)
  await expect(panel.getByRole('status')).toContainText('bought')

  const wearBtn = card.getByRole('button', { name: 'Wear piece' })
  await expect(wearBtn).toBeVisible({ timeout: 20000 })
  await wearBtn.click()

  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: auth })
    if (!res.ok()) return []
    const body = await res.json()
    return (body.items ?? []).map((item: { slot?: string; name?: string }) => `${item.slot}:${item.name}`)
  }, { timeout: 20000 }).toEqual(expect.arrayContaining([expect.stringContaining(pieceName)]))
})
