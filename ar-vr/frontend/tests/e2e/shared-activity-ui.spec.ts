import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

/**
 * Two signed-in users stand in the public mall and complete a shared activity
 * through the real UI. The gateway owns activity membership and completion, so
 * the assertion on /api/social/activities/recent is the server-side proof.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const password = 'correct-horse-1'

test.describe.configure({ timeout: 300_000 })

async function seedMallUser(page: Page, name: string): Promise<{ token: string }> {
  const email = `shared-activity-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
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
      position: { x: -10.5, y: 0, z: 82.5 },
      rotation: { x: 0, y: 0, z: 0, w: 1 },
      room_id: null,
    },
  })
  expect(moved.ok()).toBe(true)

  await page.addInitScript(value => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible({ timeout: 30000 })
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 60000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.locator('canvas').first()).toBeVisible()
  await expect(page.getByTestId('journey-bar')).toBeVisible({ timeout: 30000 })
  await expect(page.getByTestId('mall-level')).toBeVisible({ timeout: 90000 })

  const chat = page.getByTestId('mall-chat')
  await expect(chat).toBeVisible({ timeout: 30000 })
  await chat.locator('summary').click()
  await expect(page.getByTestId('mall-activity')).toBeVisible()
  return { token }
}

test('two users start, join and finish a shared activity in the mall UI', async ({ browser }) => {
  const contextA = await browser.newContext()
  const contextB = await browser.newContext()
  const pageA = await contextA.newPage()
  const pageB = await contextB.newPage()

  const a = await seedMallUser(pageA, 'Shared Activity Alice')
  const b = await seedMallUser(pageB, 'Shared Activity Bob')

  // Both presence sockets are live inside the mall.
  await expect(pageA.getByTestId('presence-count')).toBeVisible({ timeout: 30000 })
  await expect(pageB.getByTestId('presence-count')).toBeVisible({ timeout: 30000 })

  await pageA.getByRole('button', { name: 'Start Dance circle' }).click()
  await expect(pageA.getByTestId('mall-activity')).toHaveAttribute('data-state', 'lobby')
  await expect(pageB.getByRole('button', { name: 'Join activity' })).toBeVisible({ timeout: 20000 })

  await pageB.getByRole('button', { name: 'Join activity' }).click()
  await expect(pageA.getByTestId('mall-activity')).toHaveAttribute('data-state', 'active', { timeout: 20000 })
  await expect(pageB.getByTestId('mall-activity')).toHaveAttribute('data-state', 'active', { timeout: 20000 })
  await expect(pageA.getByTestId('mall-activity')).toContainText('in progress')
  await expect(pageB.getByTestId('mall-activity')).toContainText('in progress')

  await pageA.getByRole('button', { name: 'Finish shared activity' }).click()
  await expect(pageA.getByTestId('mall-activity')).toHaveAttribute('data-state', 'complete', { timeout: 20000 })
  await expect(pageB.getByTestId('mall-activity')).toHaveAttribute('data-state', 'complete', { timeout: 20000 })

  for (const token of [a.token, b.token]) {
    const recent = await pageA.request.get(`${GATEWAY}/api/social/activities/recent`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    expect(recent.ok()).toBe(true)
    const records = (await recent.json()).activities
    expect(records).toHaveLength(1)
    expect(records[0]).toMatchObject({ kind: 'dance_circle' })
    expect(records[0].participants).toHaveLength(2)
  }

  await pageA.screenshot({ path: 'test-results/shared-activity-ui.png' })
  await contextA.close()
  await contextB.close()
})
