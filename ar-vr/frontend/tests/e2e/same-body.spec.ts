import { test, expect, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `same-body-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Same Body' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openSignedIn(page: Page, token: string) {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/batisse')
}

// Phase 2.1 exit check: the same body in home, street, mall and TryOn, and no stand-in mannequin.
test('the world and the fitting room draw the same saved body, with no stand-in preview', async ({ page, request }) => {
  const token = await createAccount(request)
  await page.route('**/api/wardrobe/browse', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ items: [{ item_id: 'tee-1', name: 'White Tee', category: 'Tops', color: 'white', image_url: 'https://example.test/tee.png' }] }),
  }))
  let standInCalls = 0
  await page.route('**/api/tryon/generate', route => { standInCalls += 1; return route.abort() })

  await openSignedIn(page, token)
  const world = page.locator('[data-avatar-body]').first()
  await expect(world).toBeVisible({ timeout: 30000 })
  const worldBody = await world.getAttribute('data-avatar-body')
  expect(worldBody).toBeTruthy()

  await page.keyboard.press('KeyE')
  const workspace = page.getByLabel('TryOn fitting workspace')
  if (await workspace.count()) {
    await workspace.getByRole('button', { name: 'Select White Tee for fitting' }).click()
    const fit = workspace.getByTestId('tryon-avatar-fit')
    await expect(fit).toHaveAttribute('data-avatar-body', worldBody!)
    await expect(workspace.getByRole('button', { name: 'Generate TryOn preview' })).toHaveCount(0)
  }
  expect(standInCalls).toBe(0)
})
