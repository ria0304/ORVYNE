import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `careers-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Career User' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

// Entry uses the shared current-shell helper (title -> Continue/avatar ->
// Step inside); product assertions below are unchanged.

const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

test('career progress is validated by real activity and pays out once', async ({ page, request }) => {
  const token = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  // Current shell: careers live in the Studio drawer (CreatorPanel).
  await page.getByRole('button', { name: 'Studio' }).click()
  const panel = page.getByRole('complementary', { name: 'Studio' })
  await expect(panel).toBeVisible()

  const creditsBefore = (await (await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth(token) })).json()).wallet.credits as number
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

  // The template pays 20 credits exactly once (relative to the pre-project
  // balance; new-account starting balances are not this test's business).
  const wallet = await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth(token) })
  expect((await wallet.json()).wallet.credits).toBe(creditsBefore + 20)

  const careers = await request.get(`${GATEWAY}/api/careers`, { headers: auth(token) })
  const body = await careers.json()
  expect(body.projects).toEqual([])
  expect(body.careers.find((career: { career_key: string }) => career.career_key === 'community_host').xp).toBe(30)

  const other = await createAccount(request)
  const otherCareers = await (await request.get(`${GATEWAY}/api/careers`, { headers: auth(other) })).json()
  expect(otherCareers.projects).toEqual([])
  expect(otherCareers.careers.every((career: { xp: number }) => career.xp === 0)).toBe(true)
})
