import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Browser, type Page, type Route } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

const WYA_GARMENTS = [
  { item_id: 'wya-tee', name: 'White Tee', category: 'Tops', color: 'White', fabric: 'cotton', brand: 'ORVYNE', price: 25 },
  { item_id: 'wya-jeans', name: 'Blue Jeans', category: 'Bottoms', color: 'Blue', fabric: 'denim' },
  { item_id: 'wya-sneakers', name: 'White Sneakers', category: 'Shoes', color: 'White' },
]
const browseBody = (items: unknown[]) => JSON.stringify({ source: 'wya', count: items.length, items })
const fulfillBrowse = (route: Route, items: unknown[]) => route.fulfill({
  status: 200,
  contentType: 'application/json',
  body: browseBody(items),
})

async function register(request: APIRequestContext): Promise<{ token: string; email: string }> {
  const email = `interaction-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Interaction' },
  })
  expect(res.status()).toBe(201)
  return { token: (await res.json()).access_token, email }
}

async function signIn(page: Page, token: string) {
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
  await page.goto('/batisse')
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
}

async function buildHome(page: Page) {
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 30000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
}

const count = (page: Page) => page.getByRole('status', { name: 'Furniture count' })
const auth = (token: string) => ({ Authorization: `Bearer ${token}` })

async function freshWalkablePage(
  browser: Browser,
  request: APIRequestContext,
  browse?: (route: Route, count: number) => Promise<void> | void,
) {
  const user = await register(request)
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  let browseCount = 0
  if (browse) {
    await page.route('**/api/wardrobe/browse', async route => {
      browseCount += 1
      await browse(route, browseCount)
    })
  }
  await signIn(page, user.token)
  await buildHome(page)
  await page.getByRole('button', { name: 'Walk inside' }).click()
  return { ctx, page, user, browseCount: () => browseCount }
}

async function placeFurnitureType(page: Page, type: string) {
  await page.keyboard.press('KeyI')
  await page.getByRole('button', { name: `Add ${type} to slot` }).click()
  await page.keyboard.press('Escape')
  await page.keyboard.press('KeyF')
}

async function openWardrobeStation(page: Page) {
  await placeFurnitureType(page, 'wardrobe')
  await expect(page.getByRole('status', { name: 'Station prompt' })).toContainText('WYA Wardrobe')
  await page.keyboard.press('KeyE')
  return page.getByRole('dialog', { name: 'Station workspace' })
}

async function expectStationWorkspace(browser: Browser, request: APIRequestContext, type: string, label: string, stationId: string) {
  const { ctx, page } = await freshWalkablePage(browser, request)
  try {
    await placeFurnitureType(page, type)
    const prompt = page.getByRole('status', { name: 'Station prompt' })
    await expect(prompt).toContainText(label)
    await page.keyboard.press('KeyE')
    const workspace = page.getByRole('dialog', { name: 'Station workspace' })
    await expect(workspace).toBeVisible()
    await expect(workspace).toHaveAttribute('data-station', stationId)
    await expect(workspace.getByRole('heading', { name: label })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(prompt).toHaveCount(0)
    await expect(workspace.getByText('This station workspace is ready for its tools.')).toBeVisible()
    await expect(workspace.getByRole('list', { name: 'WYA garments' })).toHaveCount(0)
    await expect(workspace.getByRole('button', { name: /Try on|Generate jewellery|Classify fabric/ })).toHaveCount(0)
    const box = await workspace.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.width).toBeLessThan(600)
    await workspace.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(prompt).toBeVisible()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
  } finally {
    await ctx.close()
  }
}

test.describe.configure({ mode: 'serial' })

let page: Page
let token = ''
const pageErrors: string[] = []

test.beforeAll(async ({ browser, request }) => {
  ;({ token } = await register(request))
  page = await browser.newPage()
  page.on('pageerror', e => pageErrors.push(e.message))
  await signIn(page, token)
  await buildHome(page)
  await page.getByRole('button', { name: 'Walk inside' }).click()
  await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()
})

test.afterAll(async () => {
  await page.close()
})

test('1. Inventory opens and closes with I', async () => {
  const inventory = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inventory).toHaveCount(0)
  await page.keyboard.press('KeyI')
  await expect(inventory).toBeVisible()
  await page.keyboard.press('KeyI')
  await expect(inventory).toHaveCount(0)
})

test('2. Hotbar selection works', async () => {
  await page.keyboard.press('Digit3')
  await expect(page.getByRole('button', { name: /Hotbar slot 3/ })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('KeyI')
  await expect(page.getByLabel('Selected item')).toContainText('slot 3')
  await page.keyboard.press('Escape')
})

test('3. Furniture can be placed from inventory', async () => {
  const before = await count(page).innerText()
  await page.keyboard.press('KeyI')
  await page.getByRole('button', { name: 'Add coffee table to slot' }).click()
  await page.keyboard.press('Escape')
  await page.keyboard.press('KeyF')
  await expect(count(page)).not.toHaveText(before)
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(token) })
    const body = await res.json()
    return body.furniture.filter((f: any) => String(f.furniture_id).startsWith('user-')).length
  }).toBe(1)
})

test('4. Minimap opens and closes with M', async () => {
  const map = page.getByRole('region', { name: 'Minimap' })
  await expect(map).toBeVisible()
  await page.keyboard.press('KeyM')
  await expect(map).toHaveCount(0)
  await page.keyboard.press('KeyM')
  await expect(map).toBeVisible()
})

test('5. Minimap displays the player position and follows movement', async () => {
  const position = page.getByRole('status', { name: 'Player position' })
  await expect(position).toContainText(/X -?[\d.]+/)
  const before = await position.innerText()
  await page.keyboard.down('KeyW')
  await page.waitForTimeout(900)
  await page.keyboard.up('KeyW')
  await expect.poll(() => position.innerText()).not.toBe(before)
})

test('6. F3 coordinate display works', async () => {
  await page.keyboard.press('F3')
  const coords = page.getByRole('status', { name: 'Coordinates' })
  await expect(coords).toContainText('XYZ')
  await expect(coords).toContainText(/Room/)
  await expect(coords).toContainText('View: first-person')
  await expect(coords).toContainText('Mode:')
})

test('7. Luna interaction opens with L', async () => {
  await page.keyboard.press('KeyL')
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await expect(prompt).toBeVisible()
  await expect(prompt.getByRole('textbox')).toBeFocused()
})

test('8. Luna follow/stay commands change the real controller state', async () => {
  const prompt = page.getByRole('dialog', { name: 'Talk to Luna' })
  await prompt.getByRole('button', { name: 'follow', exact: true }).click()
  await expect(page.getByText('Luna is following you').first()).toBeVisible()
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(token) })
    return (await res.json()).is_following
  }).toBe(true)
  await expect(page.getByText('Following You', { exact: true })).toBeVisible()

  await prompt.getByRole('button', { name: 'stay', exact: true }).click()
  await expect(page.getByText('Luna is staying here').first()).toBeVisible()
  await expect.poll(async () => {
    const res = await page.request.get(`${GATEWAY}/api/luna/state/get_state`, { headers: auth(token) })
    return (await res.json()).is_following
  }).toBe(false)
  await expect(page.getByText('Standing Still')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(prompt).toHaveCount(0)
})

test('9. Escape closes panels before pausing, then resumes', async () => {
  await page.keyboard.press('KeyI')
  const inventory = page.getByRole('dialog', { name: 'Inventory' })
  await expect(inventory).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(inventory).toHaveCount(0)
  await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)

  await page.keyboard.press('Escape')
  const paused = page.getByRole('dialog', { name: 'Paused' })
  await expect(paused).toBeVisible()
  await expect(page.getByRole('status', { name: 'Coordinates' })).toContainText('Mode: paused')
  await paused.getByRole('button', { name: 'Resume' }).click()
  await expect(paused).toHaveCount(0)
})

test('10. Furniture persists after an actual page reload', async () => {
  const before = await count(page).innerText()
  expect(before).toContain('1 placed by you')
  await page.reload()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 30000 })
  await expect(count(page)).toHaveText(before)
  const res = await page.request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(token) })
  expect((await res.json()).furniture.filter((f: any) => String(f.furniture_id).startsWith('user-')).length).toBe(1)
})

test('12. No uncaught JavaScript errors during the journey', async () => {
  expect(pageErrors).toEqual([])
})

test('11. Two authenticated users cannot see each other\'s furniture', async ({ browser, request }) => {
  const a = await register(request)
  const b = await register(request)
  const ctxA = await browser.newContext()
  const pageA = await ctxA.newPage()
  await signIn(pageA, a.token)
  await buildHome(pageA)
  await pageA.getByRole('button', { name: 'Walk inside' }).click()
  await pageA.keyboard.press('KeyF')
  await expect(count(pageA)).toContainText('1 placed by you')

  const resA = await request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(a.token) })
  const resB = await request.get(`${GATEWAY}/api/furniture/restore`, { headers: auth(b.token) })
  expect((await resA.json()).count).toBe(1)
  expect((await resB.json()).count).toBe(0)

  const ctxB = await browser.newContext()
  const pageB = await ctxB.newPage()
  await signIn(pageB, b.token)
  await expect(count(pageB)).toContainText('0 placed by you')
  await ctxA.close()
  await ctxB.close()
})

test('13. WYA station workspace browses, selects and preserves garments', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page, browseCount } = await freshWalkablePage(browser, request, route => fulfillBrowse(route, WYA_GARMENTS))
  try {
    await page.keyboard.press('KeyE')
    await expect(page.getByRole('dialog', { name: 'Station workspace' })).toHaveCount(0)

    await placeFurnitureType(page, 'wardrobe')
    const prompt = page.getByRole('status', { name: 'Station prompt' })
    await expect(prompt).toContainText('WYA Wardrobe')

    await page.keyboard.press('KeyI')
    await expect(prompt).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(prompt).toBeVisible()

    await page.keyboard.press('Escape')
    await expect(prompt).toHaveCount(0)
    await page.getByRole('dialog', { name: 'Paused' }).getByRole('button', { name: 'Resume' }).click()
    await expect(prompt).toBeVisible()

    const downstream: string[] = []
    page.on('request', req => {
      if (req.url().includes('/api/tryon/generate') || req.url().includes('/api/velaris/mesh') || req.url().includes('/api/wardrobe/fabric-scan')) downstream.push(req.url())
    })
    const position = page.getByRole('status', { name: 'Player position' })
    const before = await position.innerText()
    const beforeBrowse = browseCount()
    await page.keyboard.press('KeyE')

    const workspace = page.getByRole('dialog', { name: 'Station workspace' })
    await expect(workspace).toBeVisible()
    await expect(workspace).toHaveAttribute('data-station', 'wardrobe')
    await expect(workspace.getByRole('heading', { name: 'WYA Wardrobe' })).toBeVisible()
    await expect(page.locator('canvas').first()).toBeVisible()
    await expect(prompt).toHaveCount(0)
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible()
    await expect(workspace).toContainText('cotton')
    await expect.poll(() => browseCount()).toBeGreaterThan(beforeBrowse)

    await workspace.getByRole('button', { name: 'Select White Tee' }).click()
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByRole('region', { name: 'Selected garment', exact: true })).toContainText('White Tee')

    await page.keyboard.press('KeyI')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    await page.keyboard.press('KeyL')
    await expect(page.getByRole('dialog', { name: 'Talk to Luna' })).toHaveCount(0)
    await expect(workspace).toBeVisible()

    await page.keyboard.press('KeyE')
    await expect(page.getByRole('dialog', { name: 'Station workspace' })).toHaveCount(1)
    await page.keyboard.down('KeyW')
    await page.waitForTimeout(300)
    await page.keyboard.up('KeyW')
    await expect(position).toHaveText(before)

    await page.getByRole('button', { name: 'Close station workspace' }).click()
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('region', { name: 'Selected garment', exact: true })).toContainText('White Tee')
    await expect(prompt).toBeVisible()
    await expect(position).toHaveText(before)

    const beforeReopen = browseCount()
    await page.keyboard.press('KeyE')
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toHaveAttribute('aria-pressed', 'true')
    await expect.poll(() => browseCount()).toBeGreaterThan(beforeReopen)

    await page.keyboard.press('Escape')
    await expect(workspace).toHaveCount(0)
    await expect(page.getByRole('dialog', { name: 'Paused' })).toHaveCount(0)
    await expect(prompt).toBeVisible()
    expect(downstream).toEqual([])

    await page.getByRole('button', { name: 'Exit walk mode' }).click()
    await expect(prompt).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('14. TryOn fitting-room station opens its shared workspace', async ({ browser, request }) => {
  test.setTimeout(90000)
  await expectStationWorkspace(browser, request, 'fitting-room', 'TryOn Fitting Room', 'fitting-room')
})

test('15. VELARIS display-case station opens its shared workspace', async ({ browser, request }) => {
  test.setTimeout(90000)
  await expectStationWorkspace(browser, request, 'display case', 'VELARIS Jewellery Display', 'display case')
})

test('16. Non-station furniture interactions remain unchanged', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request)
  try {
    await placeFurnitureType(page, 'lamp')
    await expect(page.getByRole('status', { name: 'Station prompt' })).toHaveCount(0)
    await page.keyboard.press('KeyE')
    await expect(page.getByRole('status').filter({ hasText: 'Selected lamp — press R to rotate' })).toBeVisible()
    await page.keyboard.press('KeyR')
    await expect(page.getByRole('status').filter({ hasText: 'Selected lamp — press R to rotate' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})

test('17. WYA workspace shows a loading state while browse is pending', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request, async route => {
    await new Promise(resolve => setTimeout(resolve, 2000))
    await fulfillBrowse(route, WYA_GARMENTS)
  })
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('status', { name: 'WYA garments status' })).toContainText('Loading WYA garments…')
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible({ timeout: 15000 })
  } finally {
    await ctx.close()
  }
})

test('18. WYA workspace shows an honest empty state', async ({ browser, request }) => {
  test.setTimeout(90000)
  const { ctx, page } = await freshWalkablePage(browser, request, route => fulfillBrowse(route, []))
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace).toContainText('No garments in WYA yet.')
    await expect(workspace.getByRole('list', { name: 'WYA garments' })).toHaveCount(0)
  } finally {
    await ctx.close()
  }
})

test('19. WYA workspace shows a browse error and retry reissues the request', async ({ browser, request }) => {
  test.setTimeout(90000)
  let fail = true
  const { ctx, page, browseCount } = await freshWalkablePage(browser, request, async route => {
    if (fail) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'WYA unreachable' }),
      })
      return
    }
    await fulfillBrowse(route, WYA_GARMENTS)
  })
  try {
    const workspace = await openWardrobeStation(page)
    await expect(workspace).toBeVisible()
    await expect(workspace.getByRole('alert')).toContainText('WYA unreachable')
    const retry = workspace.getByRole('button', { name: 'Retry WYA browse' })
    await expect(retry).toBeVisible()

    fail = false
    const before = browseCount()
    await retry.click()
    await expect.poll(() => browseCount()).toBeGreaterThan(before)
    await expect(workspace.getByRole('alert')).toHaveCount(0)
    await expect(workspace.getByRole('button', { name: 'Select White Tee' })).toBeVisible()
  } finally {
    await ctx.close()
  }
})
