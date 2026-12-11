import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext, name = 'Community User'): Promise<string> {
  const email = `communities-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openSignedIn(page: Page, token: string) {
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  await page.goto('/batisse')
}

async function enterWorld(page: Page) {
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
}

const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

test('a community is created, shared, moderated and enforced', async ({ page, request }) => {
  const owner = await createAccount(request, 'Community Owner')
  await openSignedIn(page, owner)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Open communities' }).click()
  const panel = page.getByRole('dialog', { name: 'Communities' })
  await expect(panel).toBeVisible()

  await panel.getByRole('button', { name: 'Create community' }).click()
  await panel.getByLabel('Community name').fill('Evening Readers')
  await panel.getByLabel('Community description').fill('A quiet circle for books.')
  await panel.getByLabel('Community category').selectOption('reading')
  await panel.getByRole('button', { name: 'Create', exact: true }).click()

  await expect(panel.getByRole('region', { name: 'Community detail' }).getByRole('heading', { name: 'Evening Readers' })).toBeVisible()
  await panel.getByLabel('Community post body').fill('Welcome to the circle.')
  await panel.getByRole('button', { name: 'Post to wall' }).click()
  await expect(panel.getByText('Welcome to the circle.')).toBeVisible()

  const member = await createAccount(request, 'Bee Reader')
  const list = await request.get(`${GATEWAY}/api/communities`, { headers: auth(member) })
  const discover = (await list.json()).discover as Array<{ community_id: string; name: string }>
  const target = discover.find(community => community.name === 'Evening Readers')!
  expect(target).toBeTruthy()
  expect((await request.post(`${GATEWAY}/api/communities/${target.community_id}/join`, { headers: auth(member) })).status()).toBe(200)
  expect((await request.post(`${GATEWAY}/api/communities/${target.community_id}/posts`, { headers: auth(member), data: { body: 'Hello from Bee.' } })).status()).toBe(201)

  await panel.getByRole('button', { name: 'Refresh community' }).click()
  await expect(panel.getByText('Hello from Bee.')).toBeVisible()
  await panel.getByRole('button', { name: 'Ban Bee Reader' }).click()
  await expect(panel.getByRole('status').filter({ hasText: 'Member banned.' })).toBeVisible()

  const blocked = await request.post(`${GATEWAY}/api/communities/${target.community_id}/posts`, { headers: auth(member), data: { body: 'Can I still post?' } })
  expect(blocked.status()).toBe(403)
})
