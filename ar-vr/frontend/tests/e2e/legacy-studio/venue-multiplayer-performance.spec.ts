import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `venue-load-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token as string
}

async function enterFirstVenue(page: Page, token: string): Promise<void> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Enter 3D venue' }).first().click()
  await expect(page.getByTestId('venue-canvas')).toBeVisible({ timeout: 30000 })
  await expect(page.getByRole('status', { name: 'Venue performance' })).toContainText('fps', { timeout: 30000 })
}

test('three visitors render each other in one venue with live frame stats', async ({ browser, request }) => {
  test.setTimeout(180000)
  const tokens = await Promise.all([
    register(request, 'Load Alice'),
    register(request, 'Load Bob'),
    register(request, 'Load Cara'),
  ])
  const contexts = await Promise.all(tokens.map(() => browser.newContext()))
  const pages = await Promise.all(contexts.map(context => context.newPage()))
  try {
    for (let index = 0; index < pages.length; index += 1) {
      await enterFirstVenue(pages[index], tokens[index])
    }
    const dialogs = pages.map(page => page.getByRole('dialog', { name: /venue$/ }))
    const samples: string[] = []
    for (const dialog of dialogs) {
      await expect.poll(async () => Number(await dialog.getAttribute('data-remote-avatars') ?? '0'), { timeout: 45000 })
        .toBeGreaterThanOrEqual(2)
      const stats = await dialog.getByRole('status', { name: 'Venue performance' }).textContent()
      expect(stats).toMatch(/\d+ fps · avg [\d.]+ ms · p95 [\d.]+ ms/)
      samples.push(stats ?? '')
    }
    // Surfaced in the test log as a small multiplayer render baseline.
    console.log('venue multiplayer frame samples:', samples)
  } finally {
    await Promise.all(contexts.map(context => context.close()))
  }
})
