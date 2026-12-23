import { expect, test, type Page } from '@playwright/test'
import { LANE_NPCS } from '../../src/game/world/npcSchedule'
import { submitRegistrationAndWaitForTitle } from './helpers'

/**
 * Pack 3 (Missions, Characters & Progression) browser coverage.
 *
 * One full loop: register → avatar → mirror (wear Warm Lane) → Studio 12
 * submit → animated rating reveal with score breakdown → next chapter
 * (Café Colours) unlocks and can be accepted → talk to Ines (friendship
 * recorded) → Codex shows the first achievement collected.
 * Needs the dev server and the gateway on :8001.
 */

async function enterWorld(page: Page): Promise<string[]> {
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const email = `pack3-${Date.now()}@example.test`
  await page.goto('/?debug=1')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Name').fill('Pack3 Tester')
  await page.getByLabel('Password').fill('pack3-password-1')
  await submitRegistrationAndWaitForTitle(page)
  await page.getByRole('button', { name: 'New Game' }).click()
  await expect(page.getByText('Who walks the Lane?')).toBeVisible()
  await page.getByRole('button', { name: 'Enter ORVYNE' }).click()
  await expect(page.getByRole('button', { name: 'Step inside' })).toBeVisible({ timeout: 30000 })
  await page.getByRole('button', { name: 'Step inside' }).click()
  await expect(page.locator('.ory-world canvas')).toBeVisible({ timeout: 30000 })
  const exploreFirst = page.getByRole('button', { name: 'Explore first' })
  if (await exploreFirst.isVisible().catch(() => false)) await exploreFirst.click()
  return pageErrors
}

const teleport = (page: Page, x: number, z: number) => page.evaluate(
  ([px, pz]) => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
    }
    win.__oryPlayer.position.set(px, 0, pz)
    win.__oryPlayer.yaw = 0
  },
  [x, z] as const,
)

const closeDrawer = async (page: Page) => {
  await page.getByRole('button', { name: 'Close' }).click()
  await page.waitForTimeout(300)
}

test('pack3 mission loop: reveal, next chapter, friendship, codex', async ({ page }) => {
  test.setTimeout(240000)
  const pageErrors = await enterWorld(page)

  // Morning at the mirror: wear the Warm Lane starter look.
  await teleport(page, -2.2, 8)
  await expect(page.locator('.ory-interact')).toContainText('mirror', { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-drawer')).toContainText(/Choose the look/, { timeout: 15000 })
  await page.getByRole('button', { name: /Warm Lane/ }).click()
  await page.getByRole('button', { name: 'Wear this look' }).click()
  await expect(page.locator('.ory-drawer')).toBeHidden({ timeout: 15000 })

  // Missions drawer: the full chapter list. The exact count grows with every
  // content pack, so assert the list is present at its known minimum (the
  // 12-mission main chain + 24 Pack 3.2 side-chain missions) instead of
  // pinning a number that goes stale; Café Colours is locked behind the first.
  await page.getByRole('button', { name: /Missions/ }).first().click()
  await expect(page.locator('.ory-mission-card').first()).toBeVisible({ timeout: 15000 })
  expect(await page.locator('.ory-mission-card').count()).toBeGreaterThanOrEqual(36)
  await expect(page.locator('.ory-drawer')).toContainText('Café Colours')
  await closeDrawer(page)

  // 10:00 at Studio 12: present the look, get the animated rating reveal.
  await page.evaluate(() => {
    const win = globalThis as unknown as { __orySeekLane: (s: number) => void }
    win.__orySeekLane(16)
  })
  await teleport(page, 0, -20)
  await expect(page.locator('.ory-interact')).toContainText(/Studio 12|Ines/, { timeout: 15000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-drawer')).toContainText(/Warm neutrals/, { timeout: 15000 })
  await page.getByRole('button', { name: /Show .* the look/ }).click()

  await expect(page.locator('.ory-star-pop--on')).toHaveCount(3, { timeout: 30000 })
  await expect(page.locator('.ory-breakdown')).toContainText('Colour harmony')
  await expect(page.locator('.ory-breakdown')).toContainText(/locality|originality/i)
  await expect(page.locator('.ory-result')).toContainText(/Judged by/)
  await page.waitForTimeout(1800)
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack3-reveal.png' })
  await closeDrawer(page)

  // Café Colours is now unlocked and acceptable from the Missions drawer.
  await page.getByRole('button', { name: /Missions/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText('Café Colours')
  await page.getByRole('button', { name: 'Accept mission' }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText('accepted', { timeout: 20000 })
  await closeDrawer(page)

  // Talk to Mara at the café. Both Mara (07:00-15:00) and Noor (10:00-18:00)
  // staff the same counter point, so a fixed teleport spot races the
  // nearest-NPC prompt. Instead seek to ~08:24 (elapsed 0 + 84s start
  // offset; Noor is still at home until 10:00) and teleport beside Mara's
  // actual rig position — lane-npcs children follow LANE_NPCS order.
  await page.evaluate(() => {
    const win = globalThis as unknown as { __orySeekLane: (s: number) => void }
    win.__orySeekLane(0)
  })
  const maraIndex = LANE_NPCS.findIndex(npc => npc.id === 'mara')
  // Seek first, then let Mara actually walk to the counter (she is en
  // route from her spawn place; teleporting beside her mid-route lands
  // near the parked car instead). Poll her rig position until arrival.
  await expect.poll(async () => page.evaluate((idx: number) => {
    const win = globalThis as unknown as {
      __oryScene?: { getObjectByName: (name: string) => { children: Array<{ position: { x: number; z: number } }> } | undefined }
    }
    const rig = win.__oryScene?.getObjectByName('lane-npcs')?.children[idx]
    return rig ? Math.hypot(rig.position.x - 6.9, rig.position.z + 12) : 999
  }, maraIndex), { timeout: 60000 }).toBeLessThan(1.2)
  await page.evaluate((idx: number) => {
    const win = globalThis as unknown as {
      __oryPlayer: { position: { set: (x: number, y: number, z: number) => void }; yaw: number }
      __oryScene?: { getObjectByName: (name: string) => { children: Array<{ position: { x: number; z: number } }> } | undefined }
    }
    const rig = win.__oryScene?.getObjectByName('lane-npcs')?.children[idx]
    if (!rig) throw new Error('Mara rig not found in lane-npcs group')
    win.__oryPlayer.position.set(rig.position.x - 1.2, 0, rig.position.z)
    win.__oryPlayer.yaw = 0
  }, maraIndex)
  await expect(page.locator('.ory-interact')).toContainText('Talk to Mara', { timeout: 20000 })
  await page.keyboard.press('KeyE')
  await expect(page.locator('.ory-luna-speech p')).toContainText('Mara:', { timeout: 20000 })
  await page.waitForTimeout(800)

  await page.getByRole('button', { name: /Friends/ }).first().click()
  await expect(page.locator('.ory-friend-row:has-text("Mara")')).toContainText(/Level [1-5]/, { timeout: 20000 })
  await closeDrawer(page)

  // Codex: First Impression collected.
  await page.getByRole('button', { name: /Memories/ }).first().click()
  await expect(page.locator('.ory-drawer')).toContainText('Your Codex')
  await expect(page.locator('.ory-codex-item--unlocked:has-text("First Impression")')).toBeVisible({ timeout: 15000 })
  await page.screenshot({ path: '/tmp/opencode/orvyne-pack3-codex.png' })

  expect(pageErrors, pageErrors.join('\n')).toEqual([])
})
