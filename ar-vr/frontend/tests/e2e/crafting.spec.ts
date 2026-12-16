import { fileURLToPath } from 'node:url'
import { test, expect, type Page } from '@playwright/test'
import { enterWorld as sharedEnterWorld, enterWorldWithPlan } from './helpers'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

test.describe.configure({ mode: 'serial' })
test.setTimeout(120000)

let page: Page
let token = ''
let auth: Record<string, string>
const runId = Date.now()
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  const email = `crafting-${Date.now()}@example.com`
  const reg = await request.post(`${GATEWAY}/api/auth/register`, { data: { email, password: 'correct-horse-1' } })
  token = (await reg.json()).access_token
  auth = { Authorization: `Bearer ${token}` }
  page = await browser.newPage()
  page.on('pageerror', error => pageErrors.push(error.message))
  await page.addInitScript((value: string) => localStorage.setItem('orvyne_token', value), token)
})

test.afterAll(async () => {
  expect(pageErrors).toEqual([])
  await page.close()
})

// Current-shell entry: title flow via shared helpers; the plan-generated
// home is uploaded once (Home Build drawer) and saved, then reused.
let homeGenerated = false
const enterWorld = async () => {
  await page.goto('/')
  if (!homeGenerated) {
    await enterWorldWithPlan(page, PLAN)
    homeGenerated = true
  } else {
    await sharedEnterWorld(page)
  }
}

const setPosition = async (x: number, z: number) => {
  // Server truth (distance validation for API collects) + client truth
  // (the current shell spawns from its local resume save, not the server
  // navigation row, so stand the player there via the world hook).
  const response = await page.request.put(`${GATEWAY}/api/navigation/state`, {
    headers: auth,
    data: { position: { x, y: 1.6, z } },
  })
  expect(response.ok()).toBeTruthy()
  await page.evaluate(([px, pz]: [number, number]) => {
    const win = globalThis as unknown as { __oryPlayer: { position: { set: (x: number, y: number, z: number) => void } } }
    win.__oryPlayer.position.set(px, 0, pz)
  }, [x, z])
  // Wait for the server-tracked position to catch up; interaction
  // validation reads the server position.
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/navigation/state`, { headers: auth })
    expect(res.ok()).toBeTruthy()
    const body = await res.json() as { position?: { x?: number; z?: number } }
    return Math.abs((body.position?.x ?? 0) - x) < 0.01 && Math.abs((body.position?.z ?? 0) - z) < 0.01
  }, { timeout: 5000 }).toBe(true)
}

const craftingState = async () => {
  const response = await page.request.get(`${GATEWAY}/api/crafting/state`, { headers: auth })
  expect(response.ok()).toBeTruthy()
  return response.json()
}

test('resource nodes are collected in place and persisted', async () => {
  await enterWorld()
  const sync = await page.request.post(`${GATEWAY}/api/crafting/nodes/sync`, {
    headers: auth,
    data: {
      nodes: [
        { node_id: `e2e-wood-${runId}`, resource_id: 'wood', room_id: 'kitchen', position_x: 3.8, position_y: 0.28, position_z: 13.5 },
      ],
    },
  })
  expect(sync.ok()).toBeTruthy()
  await page.reload()
  await enterWorld()
  await setPosition(3.8, 13.5)

  const prompt = page.getByRole('status', { name: 'Station prompt' })
  await expect(prompt).toContainText('Collect Forest wood', { timeout: 30000 })
  await page.keyboard.press('KeyE')

  await expect.poll(async () => {
    const state = await craftingState()
    return state.inventory.slots.filter((entry: any) => entry?.id === 'resource-wood')
      .reduce((sum: number, entry: any) => sum + entry.quantity, 0)
  }).toBe(2)

  const state = await craftingState()
  expect(state.progression.resources_collected).toBeGreaterThanOrEqual(2)
  expect(state.nodes.find((entry: any) => entry.node_id === `e2e-wood-${runId}`).available).toBe(false)
})

test('crafting station consumes materials and yields a placeable result', async () => {
  await enterWorld()
  await setPosition(3.8, 13.5)
  const seeded = await page.request.post(`${GATEWAY}/api/crafting/nodes/sync`, {
    headers: auth,
    data: {
      nodes: [
        { node_id: `e2e-fabric-${runId}`, resource_id: 'fabric', room_id: 'kitchen', position_x: 3.8, position_y: 0.28, position_z: 13.5 },
        { node_id: `e2e-herb-${runId}`, resource_id: 'herb', room_id: 'kitchen', position_x: 4.1, position_y: 0.28, position_z: 13.9 },
      ],
    },
  })
  expect(seeded.ok()).toBeTruthy()
  for (const [index, nodeId] of [`e2e-fabric-${runId}`, `e2e-herb-${runId}`].entries()) {
    const collect = await page.request.post(`${GATEWAY}/api/crafting/collect`, {
      headers: auth,
      data: { node_id: nodeId, request_id: `e2e-seed-${index}`, quantity: 3 },
    })
    expect(collect.ok()).toBeTruthy()
  }
  const inventory = await page.request.put(`${GATEWAY}/api/inventory/state`, {
    headers: auth,
    data: {
      slots: [
        { id: 'resource-wood', label: 'Forest wood', icon: '🪵', category: 'materials', quantity: 6, source: 'gathered' },
        { id: 'resource-fabric', label: 'Recycled fabric', icon: '🧵', category: 'materials', quantity: 5, source: 'gathered' },
      ],
      storage: [],
    },
  })
  expect(inventory.ok()).toBeTruthy()
  const station = await page.request.post(`${GATEWAY}/api/crafting/stations/sync`, {
    headers: auth,
    data: {
      stations: [
        { station_id: `e2e-workbench-${runId}`, station: 'workbench', room_id: 'kitchen', position_x: 3.8, position_y: 0.45, position_z: 13.5 },
      ],
    },
  })
  expect(station.ok()).toBeTruthy()
  await page.reload()
  await enterWorld()
  await setPosition(3.8, 13.5)

  const prompt = page.getByRole('status', { name: 'Station prompt' })
  await expect(prompt).toContainText('Crafting Workbench', { timeout: 30000 })
  await page.keyboard.press('KeyE')

  const workspace = page.getByRole('dialog', { name: 'Station workspace' })
  await expect(workspace).toBeVisible()
  await expect(workspace.getByRole('heading', { name: 'Crafting Workbench' })).toBeVisible()
  await workspace.getByRole('button', { name: 'Start crafting' }).click()
  await expect(workspace.getByText('Ready to collect')).toBeVisible({ timeout: 20000 })
  await workspace.getByRole('button', { name: 'Collect', exact: true }).click()

  await expect.poll(async () => {
    const state = await craftingState()
    return state.inventory.slots.concat(state.inventory.storage)
      .filter((entry: any) => entry?.id === 'rug')
      .reduce((sum: number, entry: any) => sum + entry.quantity, 0)
  }).toBe(1)

  const state = await craftingState()
  expect(state.progression.items_crafted).toBeGreaterThanOrEqual(1)
  expect(state.jobs.some((job: any) => job.status === 'completed' && job.station_id === `e2e-workbench-${runId}`)).toBe(true)
  await expect(workspace.getByRole('region', { name: 'Crafting history' })).toBeVisible()
})
