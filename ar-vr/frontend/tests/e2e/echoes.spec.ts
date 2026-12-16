import { expect, test, type APIRequestContext } from '@playwright/test'
import { enterWorld } from './helpers'

/**
 * ECHOES two-account journey: A leaves a real echo (server-resolved outfit),
 * B walks up, inspects it, sees the missing item's real shop price, saves it
 * to Inspiration, and A's "forget my echoes" removes it for B.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-echoes'

test.describe.configure({ timeout: 300_000 })

async function register(request: APIRequestContext, name: string) {
  const email = `echoes-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(res.status()).toBe(201)
  const body = await res.json()
  return { token: body.access_token as string, headers: { Authorization: `Bearer ${body.access_token}` } }
}

test('an echo left by A is discovered, inspected and forgotten for B', async ({ browser, request }) => {
  const author = await register(request, 'Echo Author')
  const viewer = await register(request, 'Echo Viewer')

  // A buys and wears a real mall garment, so the echo resolves a priced item.
  const catalogue = await request.get(`${GATEWAY}/api/mall/catalog?category=clothing`, { headers: author.headers })
  expect(catalogue.ok()).toBe(true)
  const product = (await catalogue.json()).items[0]
  const bought = await request.post(`${GATEWAY}/api/mall/purchase`, {
    headers: author.headers,
    data: { store_id: product.storeId, items: [{ product_id: product.id, qty: 1 }], idempotency_key: `echo-${Date.now()}` },
  })
  expect(bought.ok()).toBe(true)
  const outfit = await request.put(`${GATEWAY}/api/identity/outfit`, {
    headers: author.headers,
    data: {
      items: [{
        slot: 'top', source: 'custom', item_id: `mall:${product.id}`,
        name: product.name, category: product.category || 'clothing', color: '#1F6B4A',
      }],
    },
  })
  expect(outfit.ok()).toBe(true)

  const capture = await request.post(`${GATEWAY}/api/echoes/capture`, {
    headers: author.headers,
    data: {
      anchor_id: 'lane:dance-circle',
      activity_id: 'dance',
      pose_keyframes: [
        { t: 0, x: -6, y: 0, z: -1, yaw: 0 },
        { t: 2, x: -5.6, y: 0, z: -1.2, yaw: 0.5 },
        { t: 4, x: -6.2, y: 0, z: -0.8, yaw: -0.4 },
      ],
    },
  })
  expect(capture.status()).toBe(200)
  const echoId = (await capture.json()).echo.echo_id as string
  expect(echoId).toBeTruthy()

  const context = await browser.newContext()
  const page = await context.newPage()
  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), viewer.token)
  await page.addInitScript(() => {
    localStorage.setItem('ory-save-v1', JSON.stringify({
      version: 2, x: -6, z: -1, yaw: 0, missionId: null, savedAt: Date.now(),
      vehicle: null, laneSeconds: 90, cameraMode: 'third', pitch: 0, seat: null, place: null,
    }))
  })
  await page.goto('/')
  await enterWorld(page)

  const prompt = page.getByTestId('echo-near-prompt')
  await expect(prompt).toBeVisible({ timeout: 30000 })
  await prompt.click()

  const panel = page.getByTestId('echo-panel')
  await expect(panel).toBeVisible({ timeout: 15000 })
  await expect(panel).toContainText(product.name)
  await expect(panel).toContainText(String(product.price))
  await expect(panel).toContainText(/not in your wardrobe/i)

  await page.getByTestId('echo-save').click()
  await expect(page.getByTestId('echo-save')).toContainText(/Saved/i)

  // A forgets every echo; B's next listing no longer contains it.
  const forgotten = await request.post(`${GATEWAY}/api/echoes/forget`, { headers: author.headers })
  expect(forgotten.ok()).toBe(true)
  const remaining = await request.get(`${GATEWAY}/api/echoes?anchor_id=lane:dance-circle`, { headers: viewer.headers })
  expect(remaining.ok()).toBe(true)
  expect((await remaining.json()).echoes.map((row: { echo_id: string }) => row.echo_id)).not.toContain(echoId)

  await context.close()
})
