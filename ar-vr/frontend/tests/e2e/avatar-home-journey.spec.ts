import { fileURLToPath } from 'node:url'
import { test, expect, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Photo-replica avatar and residential-home journey against the live gateway.
 * The CPU reconstruction path derives proportions, palette, face/hair and a
 * rigged GLB from one full-body photo; back/sides are estimated and the
 * fidelity report says so. The home is a deterministic starter home until a
 * BATISSE floor plan is uploaded.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PHOTO = fileURLToPath(new URL('./fixtures/fullbody.png', import.meta.url))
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

/** Game-shell entry: title -> create account -> avatar creator -> world. */
async function enterWorldViaCreator(page: Page, opts: { photo?: boolean } = {}) {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `avatar-home-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Create an account' })).toBeVisible()
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Avatar Home')
  await page.getByLabel('Password').fill('correct-horse-1')
  await page.getByRole('button', { name: 'Create account' }).click()

  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  if (opts.photo) {
    await page.getByLabel('Photo-replica avatar photo').setInputFiles(PHOTO)
    await expect(page.getByText(/I confirm this is a photo of me/)).toBeVisible({ timeout: 30000 })
    await page.getByLabel(/I confirm this is a photo of me/).check()
    await page.getByRole('button', { name: 'Build my avatar' }).click()
    await expect(page.getByText(/Photo-replica preview/)).toBeVisible({ timeout: 60000 })
    await expect(page.getByTestId('photo-avatar-turntable')).toBeVisible()
    await expect(page.locator('p[role="note"]', { hasText: /Back and sides are estimated/ })).toBeVisible()
    await expect(page.getByText(/Face-embedding likeness: NOT TESTED/)).toBeVisible()
  }
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) {
    await exploreFirst.click()
    await page.waitForTimeout(500)
  }
  const token = await page.evaluate(() => localStorage.getItem('orvyne_token') ?? '')
  return { token, pageErrors }
}

test('photo upload generates a persistent rigged photo-replica avatar', async ({ page, request }) => {
  const { token, pageErrors } = await enterWorldViaCreator(page, { photo: true })

  const stored = await (await request.get(`${GATEWAY}/api/avatar/model`, { headers: auth(token) })).json()
  expect(stored.saved).toBe(true)
  expect(stored.generation_status).toBe('ready')
  expect(stored.model_format).toBe('reconstruction-glb-v1')
  expect(stored.model_spec.method).toBe('cpu-photo-reconstruction-v1')
  expect(stored.model_spec.palette.top).toMatch(/^#[0-9a-f]{6}$/i)
  expect(stored.model_spec.glb_url).toMatch(/^\/api\/avatar\/assets\/[0-9a-f]{32}\.glb$/)
  expect(stored.model_spec.fidelity.passed).toBe(true)
  expect(stored.model_spec.estimated_regions).toContain('back')
  expect(stored.model_spec.fidelity.face_likeness.status).toBe('NOT TESTED')

  // The public render-only GLB is reachable without owner auth and is a real GLB.
  const glb = await request.get(`${GATEWAY}${stored.model_spec.glb_url}`)
  expect(glb.status()).toBe(200)
  expect((await glb.body()).subarray(0, 4).toString()).toBe('glTF')

  // Survives a full reload: Continue re-enters with the same saved body.
  await page.reload()
  await expect(page.getByRole('button', { name: 'Continue' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 20000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const storedAgain = await (await request.get(`${GATEWAY}/api/avatar/model`, { headers: auth(token) })).json()
  expect(storedAgain.generation_status).toBe('ready')
  expect(storedAgain.model_spec.method).toBe('cpu-photo-reconstruction-v1')
  expect(storedAgain.model_spec.glb_url).toBe(stored.model_spec.glb_url)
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
  const { token, pageErrors } = await enterWorldViaCreator(page)
  const assignment = await (await request.get(`${GATEWAY}/api/home/assignment`, { headers: auth(token) })).json()
  await page.locator('button[title="Home Build"]').first().click()
  await expect(page.getByText(new RegExp(`Your lot — ${assignment.address}`))).toBeVisible({ timeout: 20000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  expect(pageErrors).toEqual([])
})
