import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test('the in-world Objects panel drives persistent interactive state', async ({ browser, request }) => {
  test.setTimeout(180000)
  const email = `objects-${Date.now()}@example.com`
  const registration = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  const token = (await registration.json()).access_token as string
  const page = await browser.newPage()
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
  try {
    await page.goto('/batisse')
    await page.getByLabel('Floor plan file').setInputFiles(PLAN)
    const scale = page.getByRole('group', { name: 'Set plan scale' })
    await expect(scale).toBeVisible({ timeout: 30000 })
    await scale.getByLabel(/longest wall/).fill('10')
    await scale.getByRole('button', { name: 'Set scale' }).click()
    await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
    const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
    if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
    await page.getByRole('button', { name: 'Walk inside' }).click()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()

    await page.getByRole('button', { name: 'Open interactive world objects' }).click()
    const panel = page.getByRole('dialog', { name: 'Interactive world objects' })
    await expect(panel).toBeVisible()
    await panel.getByRole('button', { name: 'open', exact: true }).click()
    await expect(panel.locator('pre')).toContainText('"open": true')
    await panel.getByRole('button', { name: 'lock', exact: true }).click()
    await expect(panel.locator('pre')).toContainText('"locked": true')

    const persisted = await (await page.request.get(`${GATEWAY}/api/world/objects`, { headers: { Authorization: `Bearer ${token}` } })).json()
    expect(persisted.objects[0].state.locked).toBe(true)

    await panel.getByRole('button', { name: 'Close world objects' }).click()
    await expect(panel).toBeHidden()
  } finally {
    expect(pageErrors).toEqual([])
    await page.close()
  }
})
