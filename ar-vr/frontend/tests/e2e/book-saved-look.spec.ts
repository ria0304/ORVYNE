import { expect, test } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

test('a saved look writes the What You Keep chapter', async ({ page, request }) => {
  const email = `book-look-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const registered = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Saved Look Story' },
  })
  expect(registered.status()).toBe(201)
  const token = (await registered.json()).access_token as string

  const saved = await request.post(`${GATEWAY}/api/integrate/save-look`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      name: 'E2E Keepsake Look',
      garment_type: 'outfit',
      items: [
        { kind: 'avatar_outfit', slot: 'top', source: 'wya', item_id: 'tee', name: 'White Tee', category: 'Tops', color: '#ffffff', metadata: {} },
      ],
    },
  })
  expect(saved.ok()).toBe(true)

  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Stories' }).click()
  const panel = page.getByRole('complementary', { name: 'Stories' })
  const chapter = panel.locator('details.ory-chapter').filter({ hasText: 'Chapter Seven — What You Keep' })
  await expect(chapter.locator('summary small')).toHaveText(/· written/)
  await expect(chapter).toContainText('1 keepsake kept')
})
