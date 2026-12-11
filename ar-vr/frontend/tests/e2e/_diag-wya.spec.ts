// TEMPORARY diagnostic spec - deleted after the WYA journey flake investigation.
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'
const PLAN = fileURLToPath(new URL('./fixtures/plan.png', import.meta.url))

async function register(request: APIRequestContext): Promise<string> {
  const email = `diag-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const res = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Diag' },
  })
  expect(res.status()).toBe(201)
  return (await res.json()).access_token
}

async function signIn(page: Page, token: string) {
  await page.addInitScript((t: string) => localStorage.setItem('orvyne_token', t), token)
  await page.goto('/batisse')
  await expect(page.getByRole('status', { name: 'Furniture count' })).toBeVisible({ timeout: 30000 })
}

async function buildHome(page: Page) {
  await page.getByLabel('Floor plan file').setInputFiles(PLAN)
  const scale = page.getByRole('group', { name: 'Set plan scale' })
  await expect(scale).toBeVisible({ timeout: 90000 })
  await scale.getByLabel(/longest wall/).fill('10')
  await scale.getByRole('button', { name: 'Set scale' }).click()
  await expect(page.getByText('Home generated from your floor plan')).toBeVisible({ timeout: 90000 })
}

test('diag: inventory state and fps during the WYA journey', async ({ browser, request }) => {
  test.setTimeout(300000)
  const token = await register(request)
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  page.on('crash', () => console.log('DIAG PAGE CRASHED'))
  page.on('close', () => console.log('DIAG PAGE CLOSED'))
  page.on('pageerror', e => console.log('DIAG PAGEERROR', e.message.slice(0, 120)))
  const inventoryRequests: string[] = []
  page.on('request', r => { if (r.url().includes('/api/inventory/state')) inventoryRequests.push(`${Date.now()} ${r.method()}`) })
  page.on('response', r => { if (r.url().includes('/api/inventory/state')) inventoryRequests.push(`${Date.now()} ${r.status()} ${r.request().method()}`) })
  // Same slow first inventory load the real test uses.
  await page.route('**/api/inventory/state', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    await new Promise(resolve => setTimeout(resolve, 2500))
    await route.continue()
  })
  await page.route('**/api/wardrobe/browse', route => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({ source: 'wya', count: 1, items: [{ item_id: 'wya-tee', name: 'White Tee', category: 'Tops', color: 'White', fabric: 'cotton' }] }),
  }))
  try {
    await signIn(page, token)
    const t0 = Date.now()
    await buildHome(page)
    console.log('DIAG buildHome ms', Date.now() - t0)
    const welcome = page.getByRole('dialog', { name: 'Welcome to ORVYNE' })
    if (await welcome.isVisible().catch(() => false)) await welcome.getByRole('button', { name: 'Got it' }).click()
    await page.getByRole('button', { name: 'Walk inside' }).click()
    await expect(page.getByRole('button', { name: 'Exit walk mode' })).toBeVisible()

    const fps = async (label: string) => {
      const result = await page.evaluate(() => new Promise<{ frames: number; worst: number; mean: number }>(resolve => {
        let frames = 0; let worst = 0; let last = performance.now(); const start = last
        const step = () => {
          const now = performance.now()
          worst = Math.max(worst, now - last); last = now; frames += 1
          if (now - start < 4000) requestAnimationFrame(step)
          else resolve({ frames, worst, mean: (now - start) / frames })
        }
        requestAnimationFrame(step)
      }))
      console.log(`DIAG fps[${label}]`, JSON.stringify(result))
    }
    await fps('idle')

    const hotbar = () => page.locator('button[aria-label^="Hotbar slot"]').evaluateAll(nodes => nodes.map(n => n.getAttribute('aria-label')))
    console.log('DIAG hotbar before', JSON.stringify(await hotbar()))
    await page.keyboard.press('KeyI')
    await page.getByRole('button', { name: 'Add wardrobe to slot' }).click()
    console.log('DIAG hotbar after assign', JSON.stringify(await hotbar()))
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Inventory' })).toHaveCount(0)
    console.log('DIAG inventory requests', JSON.stringify(inventoryRequests))
    await page.keyboard.press('KeyF')
    await page.waitForTimeout(1000)
    console.log('DIAG hotbar after place', JSON.stringify(await hotbar()))
    console.log('DIAG furniture count', await page.getByRole('status', { name: 'Furniture count' }).innerText())

    const prompt = page.getByRole('status', { name: 'Station prompt' })
    const readPrompt = async (step: number) => {
      const started = Date.now()
      let text = ''
      try { text = (await prompt.textContent()) ?? '' } catch (e) { text = `ERR ${(e as Error).message.slice(0, 80)}` }
      const took = Date.now() - started
      if (took > 1500) console.log('DIAG slow readPrompt', step, took, JSON.stringify(text.slice(0, 80)))
      return { text, took }
    }
    for (let attempt = 0; attempt < 3; attempt++) {
      await page.keyboard.down('KeyW')
      try {
        for (let step = 0; step < 8; step++) {
          await page.waitForTimeout(200)
          await readPrompt(step)
        }
      } finally { await page.keyboard.up('KeyW') }
      for (let step = 0; step < 16; step++) {
        await page.keyboard.down('KeyS')
        await page.waitForTimeout(200)
        await readPrompt(100 + step)
        await page.keyboard.up('KeyS')
      }
      console.log('DIAG attempt done', attempt)
    }
  } finally {
    await ctx.close()
  }
})
