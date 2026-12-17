import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'
import { LANE_NPCS } from '../../src/game/world/npcSchedule'

/**
 * One resident, one continuous session: enter the living Lane, keep the
 * starter home, wear a saved look at the mirror, buy from the shop, open
 * the TryOn fitting room (honest preview wording, no fake photoreal claim),
 * open VELARIS jewellery, chat with Luna, present the look at Studio 12 and
 * collect the stars, talk to a scheduled neighbour, drive and park the
 * cruiser, then visit a city destination — without reloading or remounting
 * the world.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

interface Hooks {
  __oryPlayer: { position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }; yaw: number }
  __oryPlace?: string | null
}

async function register(request: APIRequestContext): Promise<string> {
  const email = `full-journey-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Full Journey' },
  })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token as string
}

const setPlayer = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer
    player.position.set(px, 0, pz)
    player.yaw = 0
  },
  [x, z],
)

/** Dev-only Lane clock scrubber (same hook game-slice-lane/pack3 use). */
const seekLane = (page: Page, seconds: number) => page.evaluate(
  value => (globalThis as unknown as { __orySeekLane: (s: number) => void }).__orySeekLane(value),
  seconds,
)

async function closeDrawer(page: Page): Promise<void> {
  await page.locator('.ory-drawer header button[aria-label="Close"]').click()
  await expect(page.locator('.ory-drawer')).toBeHidden()
}

test.describe.configure({ timeout: 240_000 })

test('complete player journey: home, style, shop, fitting, jewellery and destination', async ({ page, request }) => {
  const token = await register(request)
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))

  await openSignedIn(page, token)
  await enterWorld(page)
  await expect(page.getByLabel('ORVYNE game menu')).toBeVisible()

  // Home Build: starter home renders, placements are undoable, and unsaved
  // edits survive closing the drawer.
  await page.getByRole('button', { name: /Home Build/ }).first().click()
  await expect(page.locator('.ory-plan-svg')).toBeVisible({ timeout: 20000 })
  await expect(page.locator('.ory-drawer')).toContainText(/Your lot — \d+ Orvyne Lane/)
  // Undo/redo: placing a piece is one reversible step.
  await page.locator('.ory-plan-svg').click({ position: { x: 20, y: 20 } })
  const removePiece = page.getByRole('button', { name: 'Remove' })
  await expect(removePiece).toBeVisible()
  await page.getByRole('button', { name: 'Undo last edit' }).click()
  await expect(removePiece).toBeHidden()
  await page.getByRole('button', { name: 'Redo edit' }).click()
  await expect(removePiece).toBeVisible()
  // Edit recovery: closing without saving keeps the draft for the next open.
  await closeDrawer(page)
  await page.getByRole('button', { name: /Home Build/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText(/Unsaved edits from your last visit were restored/, { timeout: 20000 })
  await page.getByRole('button', { name: 'Save home' }).click()
  await expect(page.locator('.ory-drawer')).toContainText(/Home saved/, { timeout: 20000 })
  await closeDrawer(page)

  // Mirror: wear a starter look; the canonical outfit saves to the gateway.
  await setPlayer(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 20000 })
  await page.keyboard.press('KeyE')
  const mirror = page.getByRole('complementary', { name: 'The mirror' })
  await expect(mirror).toContainText(/Choose the look/, { timeout: 15000 })
  await mirror.getByRole('button', { name: /Warm Lane/ }).click()
  await mirror.getByRole('button', { name: 'Wear this look' }).click()
  await expect(mirror).toBeHidden({ timeout: 15000 })
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/identity/outfit`, { headers: auth(token) })
    const body = await res.json() as { items?: unknown[] }
    return body.items?.length ?? 0
  }, { timeout: 15000 }).toBeGreaterThan(0)

  // Shop & inventory: buy a piece and see the server wallet/ownership.
  await page.getByRole('button', { name: 'Shop & Inventory' }).click()
  const shop = page.getByRole('complementary', { name: 'Shop & inventory' })
  await expect(shop).toBeVisible()
  const tee = shop.locator('article.ory-shop-card').filter({ has: page.getByRole('heading', { name: 'Thread tee', exact: true }) })
  await tee.getByRole('button', { name: 'Buy' }).click()
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/mall/wallet`, { headers: auth(token) })
    const wallet = (await res.json()).wallet as { owned: Record<string, number> }
    return wallet.owned['mall-denim-2'] ?? 0
  }, { timeout: 20000 }).toBe(1)
  await closeDrawer(page)

  // Fitting room: honest virtual fitting copy, previews never save.
  await page.getByRole('button', { name: 'Fitting Room' }).click()
  const fitting = page.getByRole('complementary', { name: 'Fitting room' })
  await expect(fitting).toBeVisible()
  await expect(fitting.locator('.ory-tryon-panel')).toContainText(/Virtual fitting \(TryOn\)/)
  await expect(fitting.locator('.ory-tryon-panel')).toContainText('previews never save')
  await closeDrawer(page)

  // VELARIS jewellery workshop opens inside the world.
  await page.getByRole('button', { name: 'Jewellery', exact: true }).click()
  const jewellery = page.getByRole('complementary', { name: 'Jewellery boutique' })
  await expect(jewellery).toBeVisible()
  await expect(jewellery).toContainText('Design workshop')
  await closeDrawer(page)

  // Luna: the companion answers in the drawer (provider mocked to its
  // documented contract so no live model is needed).
  await page.route('**/api/luna/chat', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      reply: 'Mock fixture: Luna answers inside the journey.',
      mode: 'mock',
      source: 'mock-fixture',
      intent: 'outfit-help',
      warnings: [],
    }),
  }))
  const lunaBox = page.getByLabel('Message Luna')
  if (!(await lunaBox.isVisible().catch(() => false))) {
    await page.getByRole('button', { name: 'Luna' }).first().click()
  }
  await lunaBox.fill('Anything to fix before Studio 12?')
  await page.getByRole('button', { name: 'Send' }).click()
  const lunaLog = page.getByLabel('Conversation with Luna')
  await expect(lunaLog).toContainText('Anything to fix before Studio 12?')
  await expect(lunaLog).toContainText('Mock fixture: Luna answers inside the journey.')
  await closeDrawer(page)

  // Mission: present the worn look at Studio 12 and collect the stars.
  await seekLane(page, 16) // 10:00
  await setPlayer(page, 0, -20)
  await expect(page.locator('.ory-interact')).toContainText(/Studio 12|Ines/, { timeout: 20000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-drawer')).toContainText(/Warm neutrals/, { timeout: 15000 })
  await page.getByRole('button', { name: /Show .* the look/ }).click()
  await expect(page.locator('.ory-star-pop--on')).toHaveCount(3, { timeout: 30000 })
  await page.waitForTimeout(1800)
  await closeDrawer(page)

  // NPC: talking to Mara is a real gateway conversation, so Luna's speech
  // line carries Mara's name. The Lane clock keeps running during the
  // earlier steps, so Mara may be anywhere on her route back to the café:
  // stand beside her current rig position each attempt instead of assuming
  // a fixed spot, and require the prompt to resolve to her.
  const maraIndex = LANE_NPCS.findIndex(npc => npc.id === 'mara')
  await expect.poll(async () => page.evaluate(async (idx: number) => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
      __oryScene?: { getObjectByName: (name: string) => { children: Array<{ position: { x: number; z: number } }> } | undefined }
    }
    const rig = win.__oryScene?.getObjectByName('lane-npcs')?.children[idx]
    if (!rig) return 'no-rig'
    // Stand 2.3 m from her (inside the 2.6 m talk radius) but try several
    // sides: café-seat prompts can outrank NPC talk, so one side can be
    // blocked by a chair.
    const car = win.__oryScene?.getObjectByName('player-car')
    const base = car
      ? Math.atan2(rig.position.z - car.position.z, rig.position.x - car.position.x)
      : Math.PI
    const attempt = ((globalThis as any).__maraAttempt = ((globalThis as any).__maraAttempt ?? 0) + 1)
    const angle = base + [0, Math.PI / 2, -Math.PI / 2, Math.PI][attempt % 4]
    win.__oryPlayer.position.set(rig.position.x + Math.cos(angle) * 2.3, 0, rig.position.z + Math.sin(angle) * 2.3)
    win.__oryPlayer.yaw = 0
    await new Promise<void>(resolve => {
      let frames = 0
      const tick = () => (++frames >= 2 ? resolve() : requestAnimationFrame(tick))
      requestAnimationFrame(tick)
    })
    return document.querySelector('.ory-interact')?.textContent ?? null
  }, maraIndex), { timeout: 60000 }).toBe('E · Talk to Mara')
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText('Mara:', { timeout: 20000 })

  // Vehicle: enter, drive and park; the server session must agree. Neighbours
  // outrank the car prompt, so circle the parked cruiser until a spot is clear.
  const interact = page.locator('.ory-interact')
  await expect.poll(async () => page.evaluate(async () => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
      __oryScene?: { getObjectByName: (name: string) => { position: { x: number; z: number } } | undefined }
    }
    const car = win.__oryScene?.getObjectByName('player-car')
    if (!car) return 'no-car'
    const attempt = ((globalThis as any).__carAttempt = ((globalThis as any).__carAttempt ?? 0) + 1)
    const angle = (attempt % 8) * (Math.PI / 4)
    win.__oryPlayer.position.set(car.position.x + Math.cos(angle) * 2.6, 0, car.position.z + Math.sin(angle) * 2.6)
    win.__oryPlayer.yaw = 0
    await new Promise<void>(resolve => {
      let frames = 0
      const tick = () => (++frames >= 2 ? resolve() : requestAnimationFrame(tick))
      requestAnimationFrame(tick)
    })
    return document.querySelector('.ory-interact')?.textContent ?? null
  }), { timeout: 30000 }).toContain('Drive the car')
  await interact.click()
  await expect(interact).toContainText('Park the car', { timeout: 15000 })
  const before = await page.evaluate(() => {
    const p = (globalThis as unknown as Hooks).__oryPlayer.position
    return { x: p.x, z: p.z }
  })
  await page.keyboard.down('KeyW')
  await expect.poll(async () => {
    const p = await page.evaluate(() => {
      const pos = (globalThis as unknown as Hooks).__oryPlayer.position
      return { x: pos.x, z: pos.z }
    })
    return Math.hypot(p.x - before.x, p.z - before.z)
  }, { timeout: 8000 }).toBeGreaterThan(0.8)
  await page.keyboard.up('KeyW')
  await page.keyboard.press('KeyE')
  await expect(interact).not.toContainText('Park the car', { timeout: 15000 })
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/vehicles/personal-cruiser/session`, { headers: auth(token) })
    return (await res.json()).session?.parked
  }, { timeout: 10000 }).toBe(true)

  // Visit a city destination through the Map drawer; world stays mounted.
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  const row = page.locator('.ory-codex-item').filter({ hasText: 'Luxury Shopping Avenue' })
  await expect(row).toHaveCount(1)
  await row.getByRole('button', { name: 'Visit' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText('Welcome to Luxury Shopping Avenue', { timeout: 20000 })
  await expect.poll(() => page.evaluate(
    () => (globalThis as unknown as Hooks).__oryPlace ?? null,
  )).toBe('luxury-shopping-avenue')

  expect(errors, errors.join('\n')).toEqual([])
})
