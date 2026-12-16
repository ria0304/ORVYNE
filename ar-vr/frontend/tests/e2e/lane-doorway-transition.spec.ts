/**
 * Lane doorway transitions (commit 65d92c6 follow-up).
 *
 * Verifies the in-world behaviour behind the NPC handoff removal:
 * - Luna follows the player through the Café Mara doorway (crosses the
 *   shopfront line, then catches up inside).
 * - A scheduled NPC (Petra, "running the Lane Boutique floor" 09-18)
 *   walks through the boutique door and ends at the interior target,
 *   with exactly one rig per NPC (no street/venue duplication).
 * Needs the dev server (?debug=1 exposes __orySeekLane) and the gateway.
 */

import { expect, test, type Page } from '@playwright/test'
import { LANE_NPCS, LANE_PLACES } from '../../src/game/world/npcSchedule'
import { START_ELAPSED_SECONDS } from '../../src/game/world/laneClock'

async function enterWorld(page: Page): Promise<void> {
  const email = `doorway-${Date.now()}@example.test`
  await page.goto('/?debug=1')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Doorway Tester')
  await page.getByLabel('Password').fill('doorway-password-1')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('button', { name: 'New Game' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
}

const teleport = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const win = globalThis as any
    win.__oryPlayer.position.set(px, 0, pz)
    win.__oryPlayer.yaw = 0
  },
  [x, z] as const,
)

const lunaPos = (page: Page) => page.evaluate(() => {
  const luna = (globalThis as any).__oryScene.getObjectByName('luna')
  return { x: luna.position.x, z: luna.position.z }
})

const playerPos = (page: Page) => page.evaluate(() => {
  const p = (globalThis as any).__oryPlayer.position
  return { x: p.x, z: p.z }
})

const rigPos = (page: Page, npcId: string) => {
  const idx = LANE_NPCS.findIndex(n => n.id === npcId)
  return page.evaluate((i: number) => {
    const scene = (globalThis as any).__oryScene
    const rig = scene.getObjectByName('lane-npcs').children[i]
    return { x: rig.position.x, z: rig.position.z }
  }, idx)
}

const dist = (a: { x: number; z: number }, b: { x: number; z: number }) =>
  Math.hypot(a.x - b.x, a.z - b.z)

test('Luna crosses the café doorway and catches up inside', async ({ page }) => {
  test.setTimeout(180_000)
  await enterWorld(page)
  // Street side of Café Mara (door plane x=8.5; street x<8.5).
  await teleport(page, LANE_PLACES.cafe.x, LANE_PLACES.cafe.z)
  // Luna settles beside the player.
  await expect.poll(async () => {
    const l = await lunaPos(page)
    const p = await playerPos(page)
    return dist(l, p)
  }, { timeout: 30000 }).toBeLessThan(6)
  // Walk the player through the café door line into the interior.
  await teleport(page, 9.5, LANE_PLACES.cafe.z)
  // Luna must cross the shopfront line (x > 8.5)…
  await expect.poll(async () => {
    const l = await lunaPos(page)
    return l.x > 8.5 ? true : false
  }, { timeout: 30000 }).toBe(true)
  // …and then catch up with the player inside.
  await expect.poll(async () => {
    const l = await lunaPos(page)
    const p = await playerPos(page)
    return dist(l, p)
  }, { timeout: 30000 }).toBeLessThan(6)
})

test('Scheduled NPC Petra crosses the boutique door and is not duplicated', async ({ page }) => {
  test.setTimeout(240_000)
  await enterWorld(page)
  // Seek to world hour 10 (Petra: "running the Lane Boutique floor" 09-18).
  // __orySeekLane sets absolute elapsed seconds on a 10 s-per-hour clock, so
  // hour 10 is 10 * 10 s from day start, minus the 08:24 start offset.
  await page.evaluate((s: number) => {
    const win = globalThis as any
    win.__orySeekLane(s)
  }, 10 * 10 - START_ELAPSED_SECONDS)
  await teleport(page, 0, 0)
  // She must pass within the door threshold while walking to the interior.
  await expect.poll(async () => {
    const p = await rigPos(page, 'petra')
    return dist(p, LANE_PLACES.boutique.door!) < 1.2 ? true : false
  }, { timeout: 60000 }).toBe(true)
  // ...and end at the boutique interior target (beyond the shopfront line).
  await expect.poll(async () => {
    const p = await rigPos(page, 'petra')
    return dist(p, LANE_PLACES.boutique) < 1.2 ? true : false
  }, { timeout: 60000 }).toBe(true)
  // Not duplicated: exactly one rig per NPC in the lane-npcs group.
  const count = await page.evaluate(() => {
    const g = (globalThis as any).__oryScene.getObjectByName('lane-npcs')
    return g.children.length
  })
  expect(count).toBe(LANE_NPCS.length)
})
