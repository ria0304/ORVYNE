import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const password = 'correct-horse-1'

async function register(request: APIRequestContext): Promise<string> {
  const email = `studio-collab-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: 'Studio Collaborator' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token as string
}

async function openCreationInEditor(page: Page, token: string, title: string): Promise<void> {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/studio')
  await expect(page.getByRole('heading', { name: 'ORVYNE Studio' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'My creations' }).click()
  const card = page.locator('article', { hasText: title })
  await expect(card).toBeVisible({ timeout: 30000 })
  await card.getByRole('button', { name: 'Open in editor' }).click()
  await expect(page.getByLabel('Creation title')).toHaveValue(title, { timeout: 30000 })
}

async function addObject(page: Page, assetId: string): Promise<void> {
  await page.getByLabel('Asset').selectOption(assetId)
  await page.getByRole('button', { name: 'Add object' }).click()
}

const hierarchy = (page: Page) => page.getByRole('listbox', { name: 'Scene hierarchy' })

test('two editors converge on newer versions and never lose unsaved work silently', async ({ browser, request }) => {
  test.setTimeout(150000)
  const token = await register(request)
  const title = `Shared studio ${Date.now()}`
  const created = await request.post(`${GATEWAY}/api/creations`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { kind: 'environment', title, data: { objects: [] }, visibility: 'private' },
  })
  expect(created.status()).toBe(201)
  const creationId = (await created.json()).creation_id as string
  expect(creationId).toBeTruthy()

  const contextA = await browser.newContext()
  const contextB = await browser.newContext()
  const a = await contextA.newPage()
  const b = await contextB.newPage()
  try {
    await openCreationInEditor(a, token, title)
    await openCreationInEditor(b, token, title)

    // A clean editor adopts a newer saved version automatically.
    await addObject(a, 'sofa-modern')
    await a.getByRole('button', { name: 'Save version' }).click()
    await expect(a.getByText('Creation updated')).toBeVisible({ timeout: 30000 })
    await expect(hierarchy(b).getByRole('option', { name: 'Modern sofa' })).toBeVisible({ timeout: 30000 })

    // B makes an unsaved local edit. A newer remote save must not wipe it.
    await addObject(b, 'lamp-floor')
    await expect(hierarchy(b).getByRole('option', { name: 'Floor lamp' })).toBeVisible()

    await addObject(a, 'dining-table-oak')
    await a.getByRole('button', { name: 'Save version' }).click()
    await expect(a.getByText('Creation updated')).toBeVisible({ timeout: 30000 })

    const banner = b.getByRole('status', { name: 'Newer shared version' })
    await expect(banner).toBeVisible({ timeout: 30000 })
    await expect(hierarchy(b).getByRole('option', { name: 'Floor lamp' })).toBeVisible()
    await expect(hierarchy(b).getByRole('option', { name: 'Oak dining table' })).toHaveCount(0)
    await expect(hierarchy(b).getByRole('option', { name: 'Modern sofa' })).toBeVisible()

    // Explicit reload is lossy by choice and adopts the latest shared scene.
    await banner.getByRole('button', { name: 'Reload latest' }).click()
    await expect(b.getByText('Loaded latest shared version')).toBeVisible({ timeout: 30000 })
    await expect(hierarchy(b).getByRole('option', { name: 'Oak dining table' })).toBeVisible()
    await expect(hierarchy(b).getByRole('option', { name: 'Modern sofa' })).toBeVisible()
    await expect(hierarchy(b).getByRole('option', { name: 'Floor lamp' })).toHaveCount(0)
  } finally {
    await contextA.close()
    await contextB.close()
  }
})
