import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Two residents on the Lane complete a shared activity through the real UI
 * (current shell). The gateway owns activity membership and completion, so
 * /api/social/activities/recent is the server-side proof for BOTH users.
 *
 * Replaces the retired shared-activity-ui.spec.ts, which drove the removed
 * legacy /batisse viewer.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const BASE = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5173'

interface Resident { page: Page; context: BrowserContext; token: string }

async function resident(browser: Browser, name: string): Promise<Resident> {
  // One context per resident: localStorage (the ORVYNE token) is per-context.
  const context = await browser.newContext({ baseURL: BASE })
  const page = await context.newPage()
  const email = `shared-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await page.request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status()).toBe(201)
  const token = (await res.json()).access_token as string
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Friends' }).click()
  await expect(page.getByRole('complementary', { name: 'Friends' })).toBeVisible()
  return { page, context, token }
}

test.describe.configure({ timeout: 300_000 })

test('two residents complete a shared dance circle and both are credited', async ({ browser }) => {
  const host = await resident(browser, 'Activity Host')
  const guest = await resident(browser, 'Activity Guest')
  try {
    // Host starts the activity; it gathers in the lobby first.
    await host.page.getByRole('button', { name: 'Start a dance circle' }).click()
    await expect(host.page.getByRole('button', { name: 'Step away' })).toBeVisible({ timeout: 20000 })

    // Guest sees the gathering and joins; the activity goes active.
    await expect(guest.page.getByRole('button', { name: 'Join' })).toBeVisible({ timeout: 30000 })
    await guest.page.getByRole('button', { name: 'Join' }).click()
    await expect(host.page.getByRole('button', { name: 'Finish together' })).toBeVisible({ timeout: 30000 })

    // Host finishes it for everyone.
    await host.page.getByRole('button', { name: 'Finish together' }).click()

    // Server-side proof: BOTH residents have the completed activity.
    for (const person of [host, guest]) {
      await expect.poll(async () => {
        const res = await person.page.request.get(`${GATEWAY}/api/social/activities/recent`, {
          headers: { Authorization: `Bearer ${person.token}` },
        })
        const body = await res.json() as { activities?: { kind?: string }[] }
        return (body.activities ?? []).map(row => row.kind ?? '')
      }, { timeout: 20000 }).toContain('dance_circle')
    }
  } finally {
    await host.context.close()
    await guest.context.close()
  }
})
