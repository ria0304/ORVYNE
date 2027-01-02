import { expect, test, type APIRequestContext } from '@playwright/test'

/**
 * The game shell adopts the durable multiplayer HTTP session protocol: a
 * signed-in player standing on the Lane holds an active public instance slot,
 * keeps it alive with heartbeats, and is placed in the destination they are in.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

test.describe.configure({ timeout: 300_000 })

async function register(request: APIRequestContext, name: string) {
  const email = `mp-session-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(res.status()).toBe(201)
  return { email, token: (await res.json()).access_token as string }
}

test('the shell joins the Lane instance and keeps it alive with heartbeats', async ({ browser, request }) => {
  const account = await register(request, 'Lane Session E2E')
  const context = await browser.newContext()
  const login = await context.request.post(`${GATEWAY}/api/auth/login`, {
    data: { email: account.email, password },
    headers: { 'X-ORVYNE-SESSION': 'cookie' },
  })
  expect(login.ok()).toBe(true)

  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('.ory-loading')).toHaveCount(0, { timeout: 60000 })
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'New Game' }).dispatchEvent('click', undefined, { timeout: 20000 })
  await page.getByLabel('Name', { exact: true }).fill('Lane Session E2E', { timeout: 20000 })
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click({ timeout: 20000 })
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Step inside' }).click({ timeout: 20000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  const skip = page.getByRole('button', { name: 'Skip tour' })
  if (await skip.isVisible().catch(() => false)) await skip.click()
  const explore = page.getByRole('button', { name: 'Explore first' })
  if (await explore.isVisible().catch(() => false)) await explore.click()

  let firstExpires = 0
  await expect.poll(async () => {
    const res = await context.request.get(`${GATEWAY}/api/world/multiplayer/sessions/current`)
    if (!res.ok()) return null
    const session = await res.json()
    firstExpires = Number(session.expires_epoch ?? 0)
    return session
  }, { timeout: 30000 }).toMatchObject({
    phase: 'active',
    destination_id: 'orvyne-lane',
    instance: { kind: 'public', status: 'active' },
  })

  // The heartbeat (15s interval) extends the session lease past its first expiry time.
  await expect.poll(async () => {
    const res = await context.request.get(`${GATEWAY}/api/world/multiplayer/sessions/current`)
    if (!res.ok()) return 0
    const session = await res.json()
    return Number(session.expires_epoch ?? 0)
  }, { timeout: 40000, intervals: [1000] }).toBeGreaterThan(firstExpires + 5)

  await context.close()
})
