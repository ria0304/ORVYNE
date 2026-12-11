import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `careers-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Career User' },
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

test('career progress is validated by real activity and pays out once', async ({ page, request }) => {
  const token = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Open careers' }).click()
  const panel = page.getByRole('dialog', { name: 'Careers and skills' })
  await expect(panel).toBeVisible()

  await panel.getByRole('button', { name: 'Start Talk with neighbours twice' }).click()
  await expect(panel.getByRole('region', { name: 'Active career projects' })).toContainText('Talk with neighbours twice')
  await expect(panel.getByRole('region', { name: 'Active career projects' })).toContainText('0/2')

  for (let index = 0; index < 2; index += 1) {
    const talked = await request.post(`${GATEWAY}/api/npcs/lumi/interact`, { headers: auth(token) })
    expect(talked.status()).toBe(200)
  }

  await panel.getByRole('button', { name: 'Refresh career progress' }).click()
  const activeProjects = panel.getByRole('region', { name: 'Active career projects' })
  await expect(activeProjects).toContainText('2/2')
  await panel.getByRole('button', { name: 'Claim Talk with neighbours twice' }).click()
  await expect(panel.getByRole('status').filter({ hasText: 'Reward claimed' })).toBeVisible()

  const wallet = await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth(token) })
  expect((await wallet.json()).wallet.credits).toBe(520)

  const careers = await request.get(`${GATEWAY}/api/careers`, { headers: auth(token) })
  const body = await careers.json()
  expect(body.projects).toEqual([])
  expect(body.careers.find((career: { career_key: string }) => career.career_key === 'community_host').xp).toBe(30)

  const other = await createAccount(request)
  const otherCareers = await (await request.get(`${GATEWAY}/api/careers`, { headers: auth(other) })).json()
  expect(otherCareers.projects).toEqual([])
  expect(otherCareers.careers.every((career: { xp: number }) => career.xp === 0)).toBe(true)
})
