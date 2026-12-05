import { fileURLToPath } from 'node:url'
import { test, expect, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Photo-to-avatar and residential-home journey against the live gateway.
 * The avatar is an honest photo-derived parametric humanoid (not
 * photogrammetry); the home is a deterministic starter home until a BATISSE
 * floor plan is uploaded.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PHOTO = fileURLToPath(new URL('./fixtures/avatar.png', import.meta.url))
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

async function createAccount(request: APIRequestContext): Promise<{ token: string; email: string }> {
  const email = `avatar-home-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Avatar Home' },
  })
  expect(res.status()).toBe(201)
  return { token: (await res.json()).access_token, email }
}

async function openSignedIn(page: Page, token: string, path: string) {
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
  await page.goto(path)
}

test('photo upload generates a persistent 3D humanoid avatar', async ({ page, request }) => {
  const { token } = await createAccount(request)
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await openSignedIn(page, token, '/avatar')

  await expect(page.getByRole('link', { name: 'Avatar' })).toBeVisible()
  await page.locator('#avatar-studio-photo').setInputFiles(PHOTO)
  await page.getByRole('img', { name: 'Uploaded avatar reference' }).waitFor()
  await page.getByRole('button', { name: 'Generate 3D avatar' }).click()

  await expect(page.getByRole('status')).toContainText('Analysing silhouette', { timeout: 20000 })
  await expect(page.getByText(/Method: photo-derived-parametric-v1/)).toBeVisible({ timeout: 30000 })
  await expect(page.getByText(/format/)).toContainText('parametric-v1')
  await expect(page.locator('canvas').first()).toBeVisible()
  await page.getByText('Honest limitations').click()
  await expect(page.getByText(/photogrammetric or biometric/i)).toBeVisible()

  const stored = await (await request.get(`${GATEWAY}/api/avatar/model`, { headers: auth(token) })).json()
  expect(stored.saved).toBe(true)
  expect(stored.generation_status).toBe('ready')
  expect(stored.model_format).toBe('parametric-v1')
  expect(stored.model_spec.method).toBe('photo-derived-parametric-v1')
  expect(stored.model_spec.palette.top).toMatch(/^#[0-9a-f]{6}$/i)

  await page.reload()
  await expect(page.getByText(/Method: photo-derived-parametric-v1/)).toBeVisible({ timeout: 20000 })
  expect(pageErrors).toEqual([])
})

test('a user gets a stable lot and a walkable starter home', async ({ request }) => {
  const { token } = await createAccount(request)
  const headers = auth(token)
  const first = await (await request.get(`${GATEWAY}/api/home/assignment`, { headers })).json()
  const second = await (await request.get(`${GATEWAY}/api/home/assignment`, { headers })).json()
  expect(first.address).toMatch(/^\d+ Orvyne Lane$/)
  expect(second.address).toBe(first.address)
  expect(second.lot_index).toBe(first.lot_index)
  expect(first.lot_index).toBeGreaterThanOrEqual(0)
  expect(first.lot_index).toBeLessThan(first.lot_count)

  const starter = await (await request.get(`${GATEWAY}/api/home/starter`, { headers })).json()
  expect(starter.ready_for_3d).toBe(true)
  expect(starter.source).toBe('starter-fallback')
  expect(starter.assignment.address).toBe(first.address)
  expect(starter.geometry.floors[0].rooms.length).toBeGreaterThanOrEqual(3)
  expect(starter.geometry.caveat).toMatch(/fallback/i)
})

test('the world shows the assigned residential address without page errors', async ({ page, request }) => {
  const { token } = await createAccount(request)
  const assignment = await (await request.get(`${GATEWAY}/api/home/assignment`, { headers: auth(token) })).json()
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  await openSignedIn(page, token, '/')
  await expect(page.getByText(new RegExp(`Starter home · ${assignment.address}`))).toBeVisible({ timeout: 20000 })
  await expect(page.getByText(/geometry derived · 3 rooms/)).toBeVisible({ timeout: 20000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  expect(pageErrors).toEqual([])
})
