import { expect, test, type APIRequestContext } from '@playwright/test'
import { enterWorld, openSignedIn } from './helpers'

/**
 * Luna chat (current shell): the Luna drawer with labelled transcript.
 * The pre-redesign /luna page (intent picker, structured fixture panels,
 * "Source: Mock fixture" chrome) was replaced by the drawer; the product
 * assertions preserved here are transcript labelling, history rendering,
 * provider payload forwarding, and local command handling without any
 * chat-provider call.
 */
const GATEWAY = process.env.E2E_GATEWAY ?? 'http://127.0.0.1:8001'

async function createAccount(request: APIRequestContext): Promise<string> {
  const email = `luna-chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
  const response = await request.post(`${GATEWAY}/api/auth/register`, {
    data: { email, password: 'correct-horse-1', full_name: 'Luna Chat' },
  })
  expect(response.status()).toBe(201)
  return (await response.json()).access_token
}

async function openLunaDrawer(page: import('@playwright/test').Page) {
  const box = page.getByLabel('Message Luna')
  if (!(await box.isVisible().catch(() => false))) {
    await page.getByRole('button', { name: 'Luna' }).click()
  }
  await expect(box).toBeVisible()
  return box
}

test('Luna drawer renders a labelled transcript from history and provider replies', async ({ page, request }) => {
  const token = await createAccount(request)
  let chatBody: { message: string; intent?: string } | null = null

  await page.route('**/api/luna/capabilities', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      mode: 'mock',
      provider: 'fixture',
      source: 'mock-fixture',
      intents: ['outfit-help', 'gap-analysis', 'conversation'],
      conversation_history: true,
      authenticated: true,
    }),
  }))
  await page.route('**/api/luna/history', route => route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      messages: [
        { role: 'user', text: 'Earlier question' },
        { role: 'assistant', text: 'Earlier answer' },
      ],
      mode: 'mock',
      source: 'wya-conversation-memory',
      conversation_history: true,
    }),
  }))
  await page.route('**/api/luna/chat', async route => {
    chatBody = route.request().postDataJSON()
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        reply: 'Mock fixture: a wardrobe gap analysis was not generated from a live service.',
        outfits: [],
        gap_analysis: { missing: ['light jacket'] },
        mode: 'mock',
        source: 'mock-fixture',
        intent: 'gap-analysis',
        fixture_id: 'gap-analysis',
        warnings: ['Mock fixture response; no live provider was contacted.'],
      }),
    })
  })

  await openSignedIn(page, token)
  await enterWorld(page)
  const box = await openLunaDrawer(page)
  await expect(page.getByText('Mock mode — local replies, nothing leaves the gateway')).toBeVisible()

  const log = page.getByLabel('Conversation with Luna')
  await expect(log).toContainText('You:')
  await expect(log).toContainText('Earlier question')
  await expect(log).toContainText('Earlier answer')

  await box.fill('What is missing from my wardrobe?')
  await page.getByRole('button', { name: 'Send' }).click()

  await expect(log).toContainText('What is missing from my wardrobe?')
  await expect(log).toContainText('Luna:')
  await expect(log).toContainText('Mock fixture: a wardrobe gap analysis was not generated from a live service.')
  expect(chatBody?.message).toBe('What is missing from my wardrobe?')
})

test('free-form in-world questions use the configured Luna chat provider', async ({ page, request }) => {
  const token = await createAccount(request)
  let chatBody: { message: string; intent?: string } | null = null

  await page.route('**/api/luna/chat', async route => {
    chatBody = route.request().postDataJSON()
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        reply: 'Mock fixture: no live stylist was contacted.',
        mode: 'mock',
        source: 'mock-fixture',
        intent: 'outfit-help',
        fixture_id: 'outfit-help',
        warnings: ['Mock fixture response; no live provider was contacted.'],
      }),
    })
  })

  await openSignedIn(page, token)
  await enterWorld(page)
  const box = await openLunaDrawer(page)
  await box.fill('What should I wear to dinner?')
  await box.press('Enter')

  await expect(page.getByLabel('Conversation with Luna')).toContainText('Mock fixture: no live stylist was contacted.', { timeout: 30000 })
  expect(chatBody?.message).toBe('What should I wear to dinner?')
  expect(chatBody?.intent).toBeUndefined()
})

const COMMANDS = ['follow', 'stay', 'closer', 'wardrobe', 'studio', 'come_home', 'go_shopping', 'find_match', 'briefing', 'help', 'status']

for (const cmd of COMMANDS) {
  test(`Luna command "${cmd}" executes locally without calling the chat provider`, async ({ page, request }) => {
    const token = await createAccount(request)
    let chatCalls = 0

    await page.route(`**/api/luna/chat`, async route => {
      chatCalls += 1
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ reply: 'unexpected chat call', mode: 'mock', source: 'mock-fixture', intent: cmd }),
      })
    })

    await openSignedIn(page, token)
    await enterWorld(page)
    const box = await openLunaDrawer(page)

    await box.fill(cmd)
    await box.press('Enter')

    // Known commands are handled locally: a Luna reply appears and the LLM
    // chat endpoint is never contacted. Some commands (wardrobe/shop/mirror)
    // then switch the drawer away, unmounting the transcript — the same
    // reply is spoken as a Luna speech bubble in the world, so poll both.
    const log = page.getByLabel('Conversation with Luna')
    await expect.poll(async () => {
      const text = await log.innerText().catch(() => '')
      const lunaLines = text.split('\n').filter(line => line.startsWith('Luna:') && line.trim().length > 'Luna:'.length)
      if (lunaLines.length) return lunaLines.length
      const speech = await page.locator('.ory-luna-speech p').innerText().catch(() => '')
      return speech.trim().length > 0 ? 1 : 0
    }, { timeout: 30000 }).toBeGreaterThan(0)
    expect(chatCalls).toBe(0)
  })
}
