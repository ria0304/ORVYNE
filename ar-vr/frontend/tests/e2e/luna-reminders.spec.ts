import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `reminders-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Reminder User' },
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

async function sendLuna(page: Page, text: string) {
  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  await prompt.getByRole('textbox').fill(text)
  await prompt.getByRole('textbox').press('Enter')
}

const serverReminders = async (request: APIRequestContext, token: string) => {
  const response = await request.get(`${GATEWAY}/api/luna/reminders`, { headers: { Authorization: `Bearer ${token}` } })
  expect(response.status()).toBe(200)
  return (await response.json()).reminders as Array<{ reminder_id: string; text: string }>
}

test('a Luna reminder is created, listed, completed and isolated per user', async ({ page, request }) => {
  const token = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)

  await sendLuna(page, 'remind me to stretch in 10 minutes')
  // Walking inside closes the home studio drawer; reopen it to see the reminders list.
  await page.getByRole('button', { name: 'Home studio', exact: true }).click()
  const panel = page.getByRole('region', { name: 'Luna reminders' })
  await expect(panel.getByRole('listitem').filter({ hasText: 'stretch' })).toBeVisible()

  const saved = await serverReminders(request, token)
  expect(saved.map(r => r.text)).toEqual(['stretch'])

  // A request without a time fails honestly and creates nothing.
  await sendLuna(page, 'remind me to dance')
  await expect(page.getByRole('status', { name: 'Luna feedback' })).toContainText('Tell me when')
  expect(await serverReminders(request, token)).toHaveLength(1)

  await panel.getByRole('button', { name: 'Complete reminder stretch' }).click()
  await expect(panel.getByRole('listitem').filter({ hasText: 'stretch' })).toHaveCount(0)
  expect(await serverReminders(request, token)).toEqual([])

  // Another reminder survives a reload.
  await sendLuna(page, 'remind me to water the plants in 30 minutes')
  await expect(panel.getByRole('listitem').filter({ hasText: 'water the plants' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('region', { name: 'Luna reminders' }).getByRole('listitem').filter({ hasText: 'water the plants' })).toBeVisible()

  // Another account never sees it.
  const other = await createAccount(request)
  expect(await serverReminders(request, other)).toEqual([])
})
