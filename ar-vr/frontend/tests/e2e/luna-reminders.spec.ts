import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `reminders-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Reminder User' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

// Entry uses the shared current-shell helper (title -> Continue/avatar ->
// Step inside); product assertions below are unchanged.

async function sendLuna(page: Page, text: string) {
  // Current shell: Luna chat lives in the Luna drawer (sidebar "Luna"),
  // whose transcript is labelled "Conversation with Luna".
  const box = page.getByLabel('Message Luna')
  if (!(await box.isVisible().catch(() => false))) {
    await page.getByRole('button', { name: 'Luna' }).click()
  }
  await expect(box).toBeVisible()
  await box.fill(text)
  await box.press('Enter')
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
  // The reminders list lives in the same Luna drawer and refreshes after
  // the chat turn that created the reminder.
  const panel = page.getByRole('region', { name: 'Luna reminders' })
  await expect(panel.getByRole('listitem').filter({ hasText: 'stretch' })).toBeVisible()

  const saved = await serverReminders(request, token)
  expect(saved.map(r => r.text)).toEqual(['stretch'])

  // A request without a time fails honestly and creates nothing.
  await sendLuna(page, 'remind me to dance')
  await expect(page.getByLabel('Conversation with Luna')).toContainText('Tell me when')
  expect(await serverReminders(request, token)).toHaveLength(1)

  await panel.getByRole('button', { name: 'Complete reminder stretch' }).click()
  await expect(panel.getByRole('listitem').filter({ hasText: 'stretch' })).toHaveCount(0)
  expect(await serverReminders(request, token)).toEqual([])

  // Another reminder survives a reload.
  await sendLuna(page, 'remind me to water the plants in 30 minutes')
  await expect(panel.getByRole('listitem').filter({ hasText: 'water the plants' })).toBeVisible()
  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Luna' }).click()
  await expect(page.getByRole('region', { name: 'Luna reminders' }).getByRole('listitem').filter({ hasText: 'water the plants' })).toBeVisible()

  // Another account never sees it.
  const other = await createAccount(request)
  expect(await serverReminders(request, other)).toEqual([])
})
