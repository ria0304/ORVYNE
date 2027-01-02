import { test, expect, type APIRequestContext } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

async function createAccount(request: APIRequestContext): Promise<{ token: string; email: string }> {
  const email = `avatar-outfit-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Outfit' },
  })
  expect(response.status()).toBe(201)
  return { token: (await response.json()).access_token, email }
}

// Entry/reload use the shared current-shell helper; the outfit byte-for-byte
// persistence assertions below are unchanged. (The pre-redesign shell showed
// the account email in its header; the current shell shows the signed-in
// game menu instead, asserted below.)

test('worn clothing and jewellery survive a real reload', async ({ page, request }) => {
  const { token } = await createAccount(request)
  const runId = Date.now()
  const saved = await request.put(`${GATEWAY}/api/identity/outfit`, {
    headers: auth(token),
    data: {
      items: [
        {
          slot: 'top',
          source: 'wya',
          item_id: `wya-tee-${runId}`,
          name: 'Blue Tee',
          category: 'Tops',
          color: 'navy',
          metadata: { kind: 'top' },
        },
        {
          slot: 'ring',
          source: 'velaris',
          item_id: `velaris-ring-${runId}`,
          name: 'Ruby Ring',
          category: 'ring',
          color: 'rose gold',
          metadata: { gemstone: 'ruby', metal: 'rose gold' },
        },
      ],
    },
  })
  expect(saved.status()).toBe(200)

  await openSignedIn(page, token)
  await enterWorld(page)
  await expect(page.getByLabel('ORVYNE game menu')).toBeVisible()
  await expect(page.locator('canvas').first()).toBeVisible({ timeout: 20000 })
  await page.reload()
  await enterWorld(page)
  await expect(page.getByLabel('ORVYNE game menu')).toBeVisible()
  await expect(page.locator('canvas').first()).toBeVisible({ timeout: 20000 })

  const restored = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: auth(token) })
  expect(restored.status()).toBe(200)
  const items = (await restored.json()).items as Array<{ slot: string; item_id: string; metadata: Record<string, unknown> }>
  expect(items.map(item => item.slot)).toEqual(['ring', 'top'])
  expect(items.find(item => item.slot === 'top')?.item_id).toBe(`wya-tee-${runId}`)
  expect(items.find(item => item.slot === 'ring')?.metadata.gemstone).toBe('ruby')
})
