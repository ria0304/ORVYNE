import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

const authHeaders = () => ({ Authorization: `Bearer ${token}` })

test.beforeAll(async ({ browser, request }) => {
  const email = `gallery-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
})

test.afterAll(async () => {
  expect(pageErrors).toEqual([])
  await page.close()
})

test('world captures are saved, viewable and deleted', async () => {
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

  await page.keyboard.press('KeyG')
  const gallery = page.getByRole('dialog', { name: 'Gallery' })
  await expect(gallery).toBeVisible()
  await gallery.getByRole('textbox', { name: 'Capture name' }).fill('Living room view')
  await gallery.getByRole('button', { name: 'Capture view' }).click()
  const item = gallery.getByRole('listitem', { name: 'Capture Living room view' })
  await expect(item).toBeVisible({ timeout: 20000 })

  const listed = await (await page.request.get(`${GATEWAY}/api/captures`, { headers: authHeaders() })).json()
  expect(listed.captures).toHaveLength(1)
  const captureId = listed.captures[0].capture_id
  const image = await page.request.get(`${GATEWAY}/api/captures/${captureId}/image`, { headers: authHeaders() })
  expect(image.status()).toBe(200)
  expect(image.headers()['content-type']).toContain('image/png')

  await item.getByRole('button', { name: 'Delete Living room view' }).click()
  await expect(gallery.getByRole('group', { name: 'Confirm capture delete' })).toBeVisible()
  await gallery.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(item).toHaveCount(0)
  const afterDelete = await (await page.request.get(`${GATEWAY}/api/captures`, { headers: authHeaders() })).json()
  expect(afterDelete.captures).toEqual([])
})
