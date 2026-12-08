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
  const email = `collections-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  await request.post(`${GATEWAY}/api/furniture/save`, {
    headers: authHeaders(),
    data: {
      furniture_id: 'user-collection-lamp', furniture_type: 'lamp', room_id: 'room-a',
      position_x: 1, position_y: 0.75, position_z: 1, rotation_y: 0,
      world_state: { placed_by_user: true },
    },
  })
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
})

test.afterAll(async () => {
  expect(pageErrors).toEqual([])
  await page.close()
})

const enterWorld = async () => {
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
}

const openCreations = async () => {
  await page.keyboard.press('KeyP')
  const creations = page.getByRole('dialog', { name: 'Creations' })
  await expect(creations).toBeVisible()
  await expect(page.getByRole('region', { name: 'Luna companion' })).toHaveCount(0)
  return creations
}

test('saved spaces restore furniture and can be deleted', async () => {
  await enterWorld()
  const creations = await openCreations()
  await creations.getByRole('textbox', { name: 'Collection name' }).fill('Reading nook')
  await creations.getByRole('button', { name: 'Save current space' }).click()
  const savedSpace = creations.getByRole('listitem', { name: 'Saved space Reading nook' })
  await expect(savedSpace).toBeVisible()
  await expect(savedSpace).toContainText('1 object')

  const listed = await (await page.request.get(`${GATEWAY}/api/collections`, { headers: authHeaders() })).json()
  expect(listed.collections).toHaveLength(1)
  const collectionId = listed.collections[0].collection_id

  await page.request.post(`${GATEWAY}/api/furniture/save`, {
    headers: authHeaders(),
    data: {
      furniture_id: 'user-collection-lamp', furniture_type: 'lamp', room_id: 'room-a',
      position_x: 8, position_y: 0.75, position_z: 8, rotation_y: 0,
      world_state: { placed_by_user: true },
    },
  })
  await page.reload()
  await enterWorld()
  const restoredPanel = await openCreations()
  await restoredPanel.getByRole('button', { name: 'Restore Reading nook' }).click()
  await expect(restoredPanel.getByRole('group', { name: 'Confirm collection action' })).toBeVisible()
  await restoredPanel.getByRole('button', { name: 'Confirm replace' }).click()
  await expect(restoredPanel.getByRole('group', { name: 'Confirm collection action' })).toHaveCount(0)

  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: authHeaders() })
    const data = await res.json()
    const lamp = data.furniture.find((item: { furniture_id: string }) => item.furniture_id === 'user-collection-lamp')
    return lamp?.position?.x
  }).toBe(1)

  await restoredPanel.getByRole('button', { name: 'Delete Reading nook' }).click()
  await restoredPanel.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(restoredPanel.getByRole('listitem', { name: 'Saved space Reading nook' })).toHaveCount(0)
  const afterDelete = await (await page.request.get(`${GATEWAY}/api/collections`, { headers: authHeaders() })).json()
  expect(afterDelete.collections).toEqual([])
  expect(collectionId).toBeTruthy()
})
