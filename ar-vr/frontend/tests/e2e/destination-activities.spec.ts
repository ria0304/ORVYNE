import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'
import { getVenueBlueprint } from '../../src/lib/venues3d'
import { localToWorld, siteForDestination } from '../../src/game/world/destinations'

/**
 * Bespoke destination activities played end-to-end in the browser: travel to
 * the venue, stand at its gold-ring activity station, and take part through
 * the real E prompt. Completion is asserted against the server's activity
 * record (GET /api/world/activities), not just local UI text.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

interface Hooks {
  __oryPlayer: {
    position: { x: number; y: number; z: number; set: (x: number, y: number, z: number) => void }
    yaw: number
  }
}

async function register(request: APIRequestContext, name: string): Promise<string> {
  const email = `dest-act-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.test`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: name },
  })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token as string
}

async function visitDestination(page: Page, name: string): Promise<void> {
  const nav = page.getByRole('navigation', { name: 'ORVYNE game menu' })
  await nav.getByRole('button', { name: 'Map' }).click()
  const row = page.locator('.ory-codex-item').filter({ hasText: name })
  await row.getByRole('button', { name: 'Visit' }).click()
  await expect(page.locator('.ory-luna-speech p')).toContainText(`Welcome to ${name}`, { timeout: 20000 })
}

function stationWorldPos(destinationId: string, activityId: string): { x: number; z: number; label: string } {
  const site = siteForDestination(destinationId)!
  const blueprint = getVenueBlueprint(destinationId)!
  const station = blueprint.interactives.find(i => i.kind === 'activity' && i.activityId === activityId)!
  expect(station, `station for ${activityId}`).toBeDefined()
  const world = localToWorld(site, blueprint.size, { x: station.position.x, z: station.position.z })
  return { ...world, label: station.label }
}

async function standAtStation(page: Page, destinationId: string, activityId: string): Promise<void> {
  const pos = stationWorldPos(destinationId, activityId)
  await page.evaluate(([x, z]) => {
    const player = (globalThis as unknown as Hooks).__oryPlayer
    player.position.set(x, 0, z)
  }, [pos.x, pos.z])
  await expect(page.locator('.ory-interact')).toContainText(pos.label, { timeout: 20000 })
}

async function expectCompleted(request: APIRequestContext, token: string, activityId: string): Promise<void> {
  await expect.poll(async () => {
    const res = await request.get(`${GATEWAY}/api/world/activities`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const body = await res.json() as { activities?: Array<{ activity_id: string }> }
    return (body.activities ?? []).some(a => a.activity_id === activityId)
  }, { timeout: 30000 }).toBe(true)
}

const pressE = (page: Page) => page.keyboard.press('KeyE')

test.describe.configure({ timeout: 240_000 })

test('botanical garden: water, grow, water again, harvest completes the activity', async ({ page, request }) => {
  const token = await register(request, 'Gardener')
  await openSignedIn(page, token)
  await enterWorld(page)
  await visitDestination(page, 'Botanical Gardens')
  await standAtStation(page, 'botanical-gardens', 'botanical-gardens:walk-the-glasshouse')

  await pressE(page) // begin
  await expect(page.locator('.ory-luna-speech p')).toContainText('Starting Walk the glasshouse', { timeout: 15000 })
  await pressE(page) // water the first seed
  await page.waitForTimeout(1200)
  await pressE(page) // water another seed
  await page.waitForTimeout(4500) // first plant grows
  await pressE(page) // water the growing plant
  await page.waitForTimeout(4500) // it becomes ready
  await pressE(page) // harvest -> goal reached (4 actions)
  await expectCompleted(request, token, 'botanical-gardens:walk-the-glasshouse')
})

test('cafe cook: three well-timed order steps complete the drink', async ({ page, request }) => {
  const token = await register(request, 'Cook')
  await openSignedIn(page, token)
  await enterWorld(page)
  await visitDestination(page, 'Food Markets')
  await standAtStation(page, 'food-markets', 'food-markets:cook-at-the-counter')

  await pressE(page) // begin
  await expect(page.locator('.ory-luna-speech p')).toContainText('Starting Cook at the counter', { timeout: 15000 })
  await pressE(page) // step 1 (inside the first-half window)
  await page.waitForTimeout(1600)
  await pressE(page) // step 2
  await page.waitForTimeout(1600)
  await pressE(page) // step 3 -> complete
  await expectCompleted(request, token, 'food-markets:cook-at-the-counter')
})

test('beach swim: steady stroke rhythm completes the swim', async ({ page, request }) => {
  const token = await register(request, 'Swimmer')
  await openSignedIn(page, token)
  await enterWorld(page)
  await visitDestination(page, 'ORVYNE Beach')
  await standAtStation(page, 'orvyne-beach', 'orvyne-beach:swim')

  await pressE(page) // begin
  await expect(page.locator('.ory-luna-speech p')).toContainText('Starting Swim', { timeout: 15000 })
  await pressE(page) // first stroke
  await page.waitForTimeout(1100)
  await pressE(page) // second stroke in rhythm
  await page.waitForTimeout(1100)
  await pressE(page) // third stroke -> complete
  await expectCompleted(request, token, 'orvyne-beach:swim')
})

test('sports climb: turning to fresh holds completes the climb', async ({ page, request }) => {
  const token = await register(request, 'Climber')
  await openSignedIn(page, token)
  await enterWorld(page)
  await visitDestination(page, 'Sports Complex')
  await standAtStation(page, 'sports-complex', 'sports-complex:climb-the-wall')

  const setYaw = (yaw: number) => page.evaluate((y: number) => new Promise<void>(resolve => {
    ;(globalThis as unknown as Hooks).__oryPlayer.yaw = y
    // Wait for world frames to dispatch the new store yaw, then clear the
    // 600 ms grip cooldown even when the render loop is loaded.
    requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(resolve, 700)))
  }), yaw)

  await pressE(page) // begin
  await expect(page.locator('.ory-luna-speech p')).toContainText('Starting Climb the wall', { timeout: 15000 })
  await pressE(page) // first grip
  await setYaw(1.2)
  await pressE(page) // new hold after turning
  await setYaw(2.4)
  await pressE(page) // third hold -> complete
  await expectCompleted(request, token, 'sports-complex:climb-the-wall')
})

test('arcade: timed presses in the gold zone complete the game within the deadline', async ({ page, request }) => {
  const token = await register(request, 'Arcade Player')
  await openSignedIn(page, token)
  await enterWorld(page)
  await visitDestination(page, 'Entertainment Complex')
  await standAtStation(page, 'entertainment-complex', 'entertainment-complex:play-an-arcade-game')

  await pressE(page) // begin (30 s skill deadline starts)
  await expect(page.locator('.ory-luna-speech p')).toContainText('Starting Play an arcade game', { timeout: 15000 })
  // Press on an 850 ms cadence (above the 750 ms scored-attempt cooldown):
  // gold windows recur every ~7.5 s, so several landings complete the goal
  // well inside the deadline. Stop as soon as the server records it.
  const deadline = Date.now() + 26000
  let completed = false
  while (Date.now() < deadline && !completed) {
    await pressE(page)
    await page.waitForTimeout(850)
    const res = await request.get(`${GATEWAY}/api/world/activities`, {
      headers: { Authorization: `Bearer ${token}` },
    })
    const body = await res.json() as { activities?: Array<{ activity_id: string }> }
    completed = (body.activities ?? []).some(a => a.activity_id === 'entertainment-complex:play-an-arcade-game')
  }
  expect(completed, 'arcade completion recorded by the server within the deadline').toBe(true)
})
