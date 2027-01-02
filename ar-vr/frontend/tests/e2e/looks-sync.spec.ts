import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Saved complete looks (current shell): a look saved via the gateway
 * integration API appears in the Wardrobe drawer's Saved looks section,
 * and wearing it writes the canonical identity outfit — the same record
 * avatar-outfit.spec.ts proves survives reloads. (The pre-redesign
 * /tryon page and its "2 worn pieces" label are gone; the drawer card
 * shows the piece count instead.)
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('a saved look can be worn from the wardrobe and persists on the shared avatar', async ({ page, request }) => {
  const email = `looks-sync-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Looks Sync' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string
  const auth = { Authorization: `Bearer ${token}` }

  const saved = await request.post(`${GATEWAY}/api/integrate/save-look`, {
    headers: auth,
    data: {
      name: 'E2E Synced Look',
      garment_type: 'top',
      items: [
        { kind: 'avatar_outfit', slot: 'top', source: 'wya', item_id: 'tee', name: 'White Tee', category: 'Tops', color: '#ffffff', metadata: {} },
        { kind: 'avatar_outfit', slot: 'bottom', source: 'wya', item_id: 'jeans', name: 'Blue Jeans', category: 'Bottoms', color: '#223344', metadata: {} },
      ],
    },
  })
  expect(saved.ok()).toBe(true)

  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel.getByText('E2E Synced Look')).toBeVisible({ timeout: 30000 })
  await expect(panel.getByText(/2 pieces/)).toBeVisible()
  await panel.getByRole('button', { name: 'Wear the E2E Synced Look look' }).click()

  await expect.poll(async () => {
    const response = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: auth })
    if (!response.ok()) return []
    const body = await response.json()
    return (body.items ?? []).map((item: { slot?: string }) => item.slot).sort()
  }, { timeout: 15000 }).toEqual(['bottom', 'top'])
})
