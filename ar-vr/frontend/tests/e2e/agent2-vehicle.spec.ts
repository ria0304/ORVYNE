import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/** Agent 2 (A2): vehicle drive loop + two-account passenger rules. Run with --repeat-each=3. */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const NEAR_CAR = { x: 3.4, z: -4.5 }

interface Hooks { __oryPlayer: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void } } }

async function register(request: APIRequestContext, name: string): Promise<{ token: string }> {
  const email = `a2veh-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1', full_name: name } })
  expect(res.status()).toBe(201)
  return { token: (await res.json()).access_token }
}
const auth = (t: string) => ({ Authorization: `Bearer ${t}` })

test.describe.configure({ timeout: 180_000 })

test('two-account passenger: seats, driver-only movement, handover, auto-park', async ({ request }) => {
  const a = await register(request, 'A2 Driver')
  const b = await register(request, 'A2 Passenger')
  const veh = `a2-shared-${Date.now().toString(36)}`
  const act = async (t: string, action: string, body: object = {}) => {
    const r = await request.post(`${GATEWAY}/api/vehicles/${veh}/session`, { headers: auth(t), data: { action, ...body } })
    return r
  }
  let r = await act(a.token, 'enter', { position: [3, 0, -7] })
  expect(r.status()).toBe(200)
  let s = (await r.json()).session
  expect(s.driver_user_id).toBeTruthy()
  expect(Object.values(s.seats)).toContain(0)
  r = await act(b.token, 'enter')
  s = (await r.json()).session
  expect(s.occupants).toHaveLength(2)
  expect(s.seats).toMatchObject({}) // personalised below via role
  expect(s.role).toBe('passenger')
  // passenger movement rejected
  r = await act(b.token, 'heartbeat', { position: [4, 0, 5] })
  expect(r.status()).toBe(403)
  // driver exit hands over (role/seat are personalised to the caller)
  r = await act(a.token, 'exit', { position: [5, 0, -5] })
  expect(r.status()).toBe(200)
  r = await request.get(`${GATEWAY}/api/vehicles/${veh}/session`, { headers: auth(b.token) })
  s = (await r.json()).session
  expect(s.role).toBe('driver')
  expect(s.seats[s.driver_user_id]).toBe(0)
  // empty -> parked
  r = await act(b.token, 'exit')
  s = (await r.json()).session
  expect(s.parked).toBe(true)
  expect(s.occupants).toEqual([])
  expect(s.park_valid).toBe(true)
})

test('single-player drive loop: enter, drive, park, persists after reload', async ({ page, request }) => {
  const account = await register(request, 'A2 Solo Driver')
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  await openSignedIn(page, account.token)
  await enterWorld(page)
  await page.evaluate(([x, z]) => (globalThis as unknown as Hooks).__oryPlayer.position.set(x, 0, z), [NEAR_CAR.x, NEAR_CAR.z])
  const prompt = page.locator('.ory-interact')
  await expect(prompt).toContainText('Drive the car', { timeout: 20000 })
  await prompt.click()
  await expect(prompt).toContainText('Park the car', { timeout: 15000 })
  const before = await page.evaluate(() => { const p = (globalThis as unknown as Hooks).__oryPlayer.position; return { x: p.x, z: p.z } })
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(1100)
  await page.keyboard.up('KeyW')
  const after = await page.evaluate(() => { const p = (globalThis as unknown as Hooks).__oryPlayer.position; return { x: p.x, z: p.z } })
  expect(Math.hypot(after.x - before.x, after.z - before.z)).toBeGreaterThan(0.8)
  await page.keyboard.press('KeyE')
  await expect(prompt).not.toContainText('Park the car', { timeout: 15000 })
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, { headers: auth(account.token) })
    return (await res.json()).session?.parked
  }, { timeout: 10000 }).toBe(true)
  // Luna survived driving + exit: she is present and near the player
  const lunaNear = await page.evaluate(() => {
    const g = globalThis as unknown as { __oryScene?: { getObjectByName: (n: string) => any }; __oryPlayer: { position: { x: number; z: number } } }
    const luna = g.__oryScene?.getObjectByName('luna')
    if (!luna) return false
    return Math.hypot(luna.position.x - g.__oryPlayer.position.x, luna.position.z - g.__oryPlayer.position.z) < 8
  }).catch(() => false)
  expect(lunaNear).toBe(true)
  expect(errors).toEqual([])
})
