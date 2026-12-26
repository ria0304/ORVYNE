import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Two real users: a visitor is invited, accepts, loads the host home, and then
 * the host revokes the session. The visitor's next guarded request must fail.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))
const password = 'correct-horse-1'

test.describe.configure({ timeout: 300_000 })

async function register(request: APIRequestContext, name: string) {
  const email = `home-visit-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password, full_name: name },
  })
  expect(res.status()).toBe(201)
  const body = await res.json()
  const id = body.user?.id ?? body.user_id ?? ''
  expect(id).toBeTruthy()
  return { token: body.access_token as string, id, email, headers: { Authorization: `Bearer ${body.access_token}` } }
}

async function visitHostHomeUi(page: Page, hostName: string): Promise<string> {
  // Current shell flow: title → avatar creator → arrival → play.
  await expect(page.locator('.ory-loading')).toHaveCount(0, { timeout: 60000 })
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 60000 })
  // dispatchEvent skips the rAF-based stable/hit-target checks that stall
  // while the world renders behind the title on a software-GL runner.
  await page.getByRole('button', { name: 'New Game' }).dispatchEvent('click', undefined, { timeout: 20000 })
  await page.getByLabel('Name', { exact: true }).fill('Visitor Home E2E', { timeout: 20000 })
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click({ timeout: 20000 })
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 60000 })
  await page.getByRole('button', { name: 'Step inside' }).click({ timeout: 20000 })
  await expect(page.locator('canvas').first()).toBeVisible()
  // First-run intro tour, then the first-mission briefing.
  const skip = page.getByRole('button', { name: 'Skip tour' })
  if (await skip.isVisible().catch(() => false)) await skip.click()
  const explore = page.getByRole('button', { name: 'Explore first' })
  if (await explore.isVisible().catch(() => false)) await explore.click()
  // Capture the visit session the UI creates when it accepts the invite.
  let sessionId = ''
  page.on('response', async res => {
    if (res.url().includes('/api/social/home-invites/accept') && res.ok()) {
      try { sessionId = (await res.json()).session_id as string } catch { /* keep waiting */ }
    }
  })
  await page.locator('.ory-side--desktop').getByRole('button', { name: /Friends/ }).click({ timeout: 20000 })
  await expect(page.getByText(hostName).first()).toBeVisible({ timeout: 15000 })
  await expect(page.getByRole('button', { name: 'Visit', exact: true })).toBeVisible({ timeout: 15000 })
  await page.getByRole('button', { name: 'Visit', exact: true }).click({ timeout: 20000 })
  // The visit starts (drawer closes, host home loads); Luna's welcome line is
  // transient (idle hums overwrite it), so poll the captured accept response.
  await expect.poll(() => sessionId, { timeout: 60000 }).toBeTruthy()
  return sessionId
}

test('invited visitor loads the host home and loses access on revocation', async ({ browser, request }) => {
  const host = await register(request, 'Host Home E2E')
  const visitor = await register(request, 'Visitor Home E2E')

  const upload = await request.post(`${GATEWAY}/api/batisse/upload`, {
    headers: host.headers,
    multipart: { file: { name: 'plan.png', mimeType: 'image/png', buffer: readFileSync(PLAN) } },
  })
  expect(upload.ok()).toBe(true)
  const uploaded = await upload.json()
  if (!uploaded.ready_for_3d) {
    const scaled = await request.post(`${GATEWAY}/api/batisse/scale-from-longest-wall`, {
      headers: host.headers,
      data: { length: 10, unit: 'm' },
    })
    expect(scaled.ok()).toBe(true)
  }

  const placed = await request.post(`${GATEWAY}/api/furniture/save`, {
    headers: host.headers,
    data: { furniture_type: 'lamp', room_id: 'living', position_x: 1, position_y: 0, position_z: 2, rotation_y: 0 },
  })
  expect(placed.ok()).toBe(true)
  const furnitureId = (await placed.json()).furniture_id as string

  const friendReq = await request.post(`${GATEWAY}/api/social/friend-requests`, {
    headers: visitor.headers,
    data: { user_id: host.id },
  })
  expect(friendReq.ok()).toBe(true)
  const requestId = (await friendReq.json()).request_id
  const accepted = await request.post(`${GATEWAY}/api/social/friend-requests/accept`, {
    headers: host.headers,
    data: { request_id: requestId },
  })
  expect(accepted.ok()).toBe(true)
  const policy = await request.put(`${GATEWAY}/api/social/me/profile`, {
    headers: host.headers,
    data: { home_visit_policy: 'invite' },
  })
  expect(policy.ok()).toBe(true)
  const invite = await request.post(`${GATEWAY}/api/social/home-invites`, {
    headers: host.headers,
    data: { invitee_user_id: visitor.id },
  })
  expect(invite.ok()).toBe(true)


  const context = await browser.newContext()
  // Browser sessions live in the gateway's httpOnly cookie (legacy
  // localStorage tokens are no longer sent). Sign in through the shared
  // context request so the Set-Cookie lands in this browser context.
  const login = await context.request.post(`${GATEWAY}/api/auth/login`, {
    data: { email: visitor.email, password },
    headers: { 'X-ORVYNE-SESSION': 'cookie' },
  })
  expect(login.ok()).toBe(true)
  const page = await context.newPage()
  await page.goto('/')
  const sessionId = await visitHostHomeUi(page, 'Host Home E2E')
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible({ timeout: 30000 })

const guestRestore = await request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: { ...visitor.headers, 'X-Visit-Host-Id': host.id },
  })
  expect(guestRestore.ok()).toBe(true)
  const restored = await guestRestore.json()
  expect(restored.visiting_host_id).toBe(host.id)
  expect(restored.furniture.some((item: any) => item.furniture_id === furnitureId)).toBe(true)

  const mutation = await page.request.post(`${GATEWAY}/api/furniture/save`, {
    headers: { ...visitor.headers, 'X-Visit-Host-Id': host.id },
    data: { furniture_type: 'table', room_id: 'living', position_x: 0, position_y: 0, position_z: 0, rotation_y: 0 },
  })
  expect(mutation.status()).toBe(403)

  const revoke = await request.post(`${GATEWAY}/api/social/home-visits/revoke`, {
    headers: host.headers,
    data: { session_id: sessionId },
  })
  expect(revoke.ok()).toBe(true)

  const denied = await page.request.get(`${GATEWAY}/api/furniture/restore`, {
    headers: { ...visitor.headers, 'X-Visit-Host-Id': host.id },
  })
  expect(denied.status()).toBe(403)

  const homeSocket = await page.evaluate(async ({ gateway, token, hostId }) => {
    const url = `${gateway.replace(/^http/, 'ws')}/api/world/presence?token=${encodeURIComponent(token)}&scope=${encodeURIComponent(`home:${hostId}`)}`
    return await new Promise<number>((resolve, reject) => {
      const ws = new WebSocket(url)
      const timer = setTimeout(() => reject(new Error('home socket was not closed')), 10000)
      ws.onclose = event => { clearTimeout(timer); resolve(event.code) }
      ws.onerror = () => { /* close follows */ }
    })
  }, { gateway: GATEWAY, token: visitor.token, hostId: host.id })
  expect(homeSocket).toBe(1006)

  await context.close()
})
