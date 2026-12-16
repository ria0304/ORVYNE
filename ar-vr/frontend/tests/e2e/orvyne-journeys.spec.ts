import { test, expect, type APIRequestContext, type Browser } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Journeys through the signed-in app (current shell). Every user here is a
 * real ORVYNE account created through the gateway (there is no other way
 * to get a session). Pre-redesign per-service pages (/wardrobe,
 * /jewellery, /batisse) are now drawers in the one game shell; product
 * assertions (signed-in landing, camera toggle, starter home, honest
 * wardrobe/VELARIS states, Luna companion presence, per-user isolation)
 * are preserved against those equivalents.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<{ token: string; email: string }> {
  const email = `journey-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1', full_name: 'Journey' } })
  expect(res.status()).toBe(201)
  return { token: (await res.json()).access_token, email }
}

const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

test('Journey A: signed-in startup, WebGL context, no uncaught errors', async ({ page, request }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible()
  await expect(page.locator('canvas').first()).toBeVisible({ timeout: 20000 })
  const webgl = await page.evaluate(() => !!(document.querySelector('canvas') as HTMLCanvasElement | null)?.getContext('webgl2'))
  expect(webgl).toBe(true)
  expect(errors).toEqual([])
})

test('Journey B: first/third person toggle and walk mode', async ({ page, request }) => {
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  // V toggles follow <-> first-person; the HUD announces first-person with
  // a cam hint status (the Perspective: button of the old shell is gone).
  const hint = page.getByText('First-person — V returns to follow')
  await expect(hint).toHaveCount(0)
  await page.keyboard.press('KeyV')
  await expect(hint).toBeVisible()
  await page.keyboard.press('KeyV')
  await expect(hint).toHaveCount(0)
  await expect(page.locator('canvas').first()).toBeVisible()
})

test('Journey C: a new user is provisioned a deterministic starter home', async ({ page, request }) => {
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Home Build' }).click()
  const panel = page.getByRole('complementary', { name: 'Home build' })
  await expect(panel).toBeVisible()
  await expect(panel.getByText(/Your lot — \d+ Orvyne Lane/)).toBeVisible()
  await expect(panel.getByText('Living room').first()).toBeVisible()
})

test('Journey D: wardrobe drawer; with WYA linked it shows real data or an honest failure', async ({ page, request }) => {
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Wardrobe' }).click()
  const panel = page.getByRole('complementary', { name: 'Wardrobe' })
  await expect(panel).toBeVisible()
  const me = await (await request.get(`${GATEWAY}/api/auth/me`, { headers: auth(token) })).json()
  if (me.services.wya === 'linked') {
    await expect(panel.getByText('Your WYA wardrobe is empty.')).toBeVisible()
  } else {
    await expect(panel.getByRole('alert')).toContainText('still works')
  }
})

test('Journey E: VELARIS workshop generation either returns a result or fails visibly', async ({ page, request }) => {
  test.setTimeout(240000)
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Jewellery' }).click()
  const panel = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(panel).toBeVisible()
  await panel.getByRole('button', { name: 'Generate 3D piece' }).click()
  // VELARIS may be down in this environment: either the mesh viewer canvas
  // appears or an honest alert explains the failure — never silence.
  await expect.poll(async () => {
    const alert = await panel.getByRole('alert').count()
    const canvases = await panel.locator('canvas').count()
    return alert > 0 || canvases > 0
  }, { timeout: 90000 }).toBe(true)
})

test('Journey E2: a stale VELARIS result is cleared on a failed request', async ({ page, request }) => {
  const { token } = await createAccount(request)
  await page.route('**/api/jewellery/designs', route => route.fulfill({
    status: 200, contentType: 'application/json',     body: JSON.stringify({ trends: [{ name: 'Cached trend' }] }),
  }))
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Jewellery' }).click()
  const panel = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(panel.getByText('Cached trend')).toBeVisible({ timeout: 20000 })

  await page.unroute('**/api/jewellery/designs')
  await page.route('**/api/jewellery/designs', route => route.fulfill({
    status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'trends unavailable' }),
  }))
  await page.reload()
  await enterWorld(page)
  await page.getByRole('button', { name: 'Jewellery' }).click()
  const panelAfter = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(panelAfter.getByText('Cached trend')).toHaveCount(0)
})

test('Journey F: Luna companion is present in the home', async ({ page, request }) => {
  const { token } = await createAccount(request)
  await openSignedIn(page, token)
  await enterWorld(page)
  await page.getByRole('button', { name: 'Luna' }).click()
  await expect(page.getByLabel('Conversation with Luna')).toBeVisible()
  await expect(page.getByText(/Bond level \d\/5/)).toBeVisible()
})

test('Journey H: two users never see each other\'s state', async ({ browser, request }) => {
  const a = await createAccount(request)
  const b = await createAccount(request)

  // A saves a position, a room function and a furniture piece.
  await request.put(`${GATEWAY}/api/navigation/state`, { headers: auth(a.token), data: { position: { x: 7, y: 1.6, z: 9 }, room_id: 'kitchen' } })
  await request.post(`${GATEWAY}/api/integrate/assign-room-function`, { headers: auth(a.token), data: { room_id: 'r1', function: 'wardrobe' } })
  await request.post(`${GATEWAY}/api/furniture/save`, { headers: auth(a.token), data: { furniture_id: 'sofa-1', furniture_type: 'sofa', room_id: 'r1' } })

  const stateB = await (await request.get(`${GATEWAY}/api/navigation/state`, { headers: auth(b.token) })).json()
  expect(stateB.saved).toBe(false)
  expect((await (await request.get(`${GATEWAY}/api/integrate/room-assignments`, { headers: auth(b.token) })).json()).assignments).toEqual({})
  expect((await (await request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(b.token) })).json()).count).toBe(0)
  expect((await request.get(`${GATEWAY}/api/batisse/geometry`, { headers: auth(b.token) })).status()).toBe(404)

  // Two separate browser contexts show two separate signed-in sessions.
  const open = async (browser: Browser, acct: { token: string }) => {
    const ctx = await browser.newContext()
    const page = await ctx.newPage()
    await openSignedIn(page, acct.token)
    await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible()
    return ctx
  }
  const ctxA = await open(browser, a)
  const ctxB = await open(browser, b)
  await ctxA.close()
  await ctxB.close()
})
