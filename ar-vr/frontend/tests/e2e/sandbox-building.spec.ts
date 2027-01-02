import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  const email = `building-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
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
})

test.afterAll(async () => {
  await page.close()
})

const count = () => page.getByRole('status', { name: 'Furniture count' })

const savedFurniture = async () => {
  const response = await page.request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  const data = await response.json()
  return (data.furniture ?? []).filter((item: { furniture_id: string }) => item.furniture_id.startsWith('user-'))
}

test('B opens a valid placement preview and F confirms it', async () => {
  await page.keyboard.press('KeyB')
  await expect(page.getByRole('status', { name: 'Building preview' })).toContainText('Placing lamp')
  await expect(page.getByRole('status', { name: 'Placement status' })).toContainText('Valid position')
  await page.keyboard.press('KeyR')
  await page.keyboard.press('KeyF')
  await expect(page.getByRole('status', { name: 'Building preview' })).toHaveCount(0)
  await expect(count()).toContainText('1 placed by you')
  const items = await savedFurniture()
  expect(items).toHaveLength(1)
  expect(items[0].furniture_type).toBe('lamp')
  expect(Number.isFinite(items[0].rotation_y)).toBe(true)
  expect(items[0].world_state.placed_by_user).toBe(true)
})

test('a selected object can be duplicated', async () => {
  await page.keyboard.press('KeyE')
  await expect(page.getByRole('status').filter({ hasText: 'Selected lamp' })).toBeVisible()
  await page.getByRole('button', { name: 'Duplicate' }).click()
  await expect(count()).toContainText('2 placed by you')
  await expect.poll(async () => (await savedFurniture()).length).toBe(2)
})

test('B moves the selected object through the preview and persists the new transform', async () => {
  const before = await savedFurniture()
  await page.getByRole('button', { name: 'Move (B)' }).click()
  await expect(page.getByRole('status', { name: 'Building preview' })).toContainText('Moving lamp')
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(350)
  await page.keyboard.up('KeyW')
  await page.keyboard.press('KeyR')
  await page.keyboard.press('KeyF')
  await expect(page.getByRole('status', { name: 'Building preview' })).toHaveCount(0)
  await expect.poll(async () => {
    const after = await savedFurniture()
    return after.some(item => {
      const old = before.find(candidate => candidate.furniture_id === item.furniture_id)
      return old && (
        old.position.x !== item.position.x
        || old.position.z !== item.position.z
        || old.rotation_y !== item.rotation_y
      )
    })
  }).toBe(true)
})

test('removal can be undone and the object returns to its saved position', async () => {
  await page.getByRole('button', { name: 'Remove' }).click()
  await expect(count()).toContainText('1 placed by you')
  await page.getByRole('button', { name: 'Undo furniture removal' }).click()
  await expect(count()).toContainText('2 placed by you')
  await expect.poll(async () => (await savedFurniture()).length).toBe(2)
})

test('sandbox building produces no uncaught page errors', async () => {
  expect(pageErrors).toEqual([])
})
