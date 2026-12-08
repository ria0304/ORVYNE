import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const FIXTURE = fileURLToPath(new URL('../../src/lib/__fixtures__/batisse-door-geometry.json', import.meta.url))
const GEOMETRY = JSON.parse(readFileSync(FIXTURE, 'utf8'))

const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Headers': 'authorization,content-type',
  'Access-Control-Allow-Methods': 'GET,POST,PUT,OPTIONS',
}

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

const stubGeometry = async (target: Page, geometry: unknown) => {
  await target.unroute('**/api/batisse/geometry')
  await target.route('**/api/batisse/geometry', async route => {
    if (route.request().method() === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: CORS, body: '' })
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      headers: CORS,
      body: JSON.stringify({ ready_for_3d: true, geometry }),
    })
  })
}

let savedNavigation: any = null
const navigationPuts: any[] = []

const stubNavigation = async (target: Page) => {
  await target.unroute('**/api/navigation/state')
  await target.route('**/api/navigation/state', async route => {
    const method = route.request().method()
    if (method === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: CORS, body: '' })
      return
    }
    if (method === 'PUT') {
      navigationPuts.push(JSON.parse(route.request().postData() ?? '{}'))
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        headers: CORS,
        body: JSON.stringify({ success: true }),
      })
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      headers: CORS,
      body: JSON.stringify(savedNavigation),
    })
  })
}

const restoreWith = async (position: { x: number; y: number; z: number }, roomId: string | null) => {
  savedNavigation = {
    saved: true,
    position,
    rotation: { x: 0, y: 0, z: 0, w: 1 },
    room_id: roomId,
  }
  await stubNavigation(page)
  navigationPuts.length = 0
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
}

const restoredPuts = (position: { x: number; z: number }) => navigationPuts.filter(b =>
  b.position && Math.abs(b.position.x - position.x) < 0.01 && Math.abs(b.position.z - position.z) < 0.01)

const savedState = async () => {
  const res = await page.request.get(`${GATEWAY}/api/navigation/state`, {
    headers: { Authorization: `Bearer ${token}` },
  })
  return res.json()
}

const walk = async (key: 'KeyW' | 'KeyS', ms = 750) => {
  await page.keyboard.down(key)
  await page.waitForTimeout(ms)
  await page.keyboard.up(key)
}

test.beforeAll(async ({ browser, request }) => {
  const email = `doors-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
  await stubGeometry(page, GEOMETRY)
})

test.afterAll(async () => {
  await page.close()
})

test('builds the two-room home and spawns in Room A', async () => {
  await page.goto('/batisse')
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(page.getByText('2 rooms', { exact: false })).toBeVisible()
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
})

test('walking through the doorway enters Room B and persists the room', async () => {
  await walk('KeyW')
  await expect(page.getByText('Room: Room B', { exact: true })).toBeVisible()
  await expect.poll(async () => (await savedState()).room_id).toBe('room-b')
  const state = await savedState()
  expect(state.position.z).toBeLessThan(0)
})

test('reload restores Room B and walking back enters Room A', async () => {
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByText('Room: Room B', { exact: true })).toBeVisible()
  await walk('KeyS')
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
  await expect.poll(async () => (await savedState()).room_id).toBe('room-a')
})

test('minimap, coordinates and inventory still work after door traversal', async () => {
  const map = page.getByRole('region', { name: 'Minimap' })
  await expect(map).toBeVisible()
  await page.keyboard.press('KeyM')
  await expect(map).toHaveCount(0)
  await page.keyboard.press('KeyM')
  await expect(map).toBeVisible()
  await page.keyboard.press('F3')
  await expect(page.getByRole('status', { name: 'Coordinates' })).toContainText(/Room A|Room B/)
  await page.keyboard.press('F3')
  await page.keyboard.press('KeyI')
  await expect(page.getByRole('dialog', { name: 'Inventory' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
})

test('a doorway narrower than the player plus wall thickness is not walkable', async () => {
  const narrow = JSON.parse(JSON.stringify(GEOMETRY))
  narrow.floors[0].wall_thickness = 0.35
  for (const wall of narrow.floors[0].walls) wall.thickness = 0.35
  await stubGeometry(page, narrow)
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
  if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await walk('KeyW')
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
  expect((await savedState()).room_id).toBe('room-a')
  expect(pageErrors).toEqual([])
})

test('restore keeps a saved room that matches the restored coordinates', async () => {
  const position = { x: 3, y: 0, z: 2 }
  await restoreWith(position, 'room-a')
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
  expect(restoredPuts(position)).toHaveLength(0)
})

test('restore derives room from XYZ when the saved room disagrees and persists the correction', async () => {
  const position = { x: 3, y: 0, z: 2 }
  await restoreWith(position, 'room-b')
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
  await expect.poll(() => restoredPuts(position).some(b => b.room_id === 'room-a'), { timeout: 1500 }).toBe(true)
  expect(restoredPuts(position).some(b => b.room_id === 'room-b')).toBe(false)
})

test('restore derives room from XYZ when the saved room is null', async () => {
  const position = { x: 3, y: 0, z: 2 }
  await restoreWith(position, null)
  await expect(page.getByText('Room: Room A', { exact: true })).toBeVisible()
  await expect.poll(() => restoredPuts(position).some(b => b.room_id === 'room-a'), { timeout: 1500 }).toBe(true)
})

test('restore clears the saved room when coordinates are outside all polygons', async () => {
  const position = { x: 30, y: 0, z: 30 }
  await restoreWith(position, 'room-b')
  await expect(page.getByText(/^Room: /)).toHaveCount(0)
  await expect.poll(() => restoredPuts(position).some(b => b.room_id === null), { timeout: 1500 }).toBe(true)
  expect(pageErrors).toEqual([])
})
