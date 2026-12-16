import { defineConfig } from '@playwright/test'

// Specs call the gateway directly via E2E_GATEWAY (default :8001 in each
// spec). When global-setup spawns the isolated gateway on an alternate
// ORVYNE_E2E_GATEWAY_PORT, publish it here — config loads in the main
// process before workers fork, so every worker inherits the right URL.
process.env.E2E_GATEWAY ??= `http://127.0.0.1:${process.env.ORVYNE_E2E_GATEWAY_PORT || 8001}`

export default defineConfig({
  testDir: './tests/e2e',
  globalSetup: './tests/e2e/global-setup.ts',
  globalTeardown: './tests/e2e/global-teardown.ts',
  // Temporary diagnostics live beside the suite but are not part of it.
  // Legacy /studio specs are retired (route removed in the game-shell
  // redesign); see tests/e2e/legacy-studio/README.md.
  // doors.spec.ts targeted the removed legacy /batisse viewer page (its
  // room-restore behaviour went with it); doorway traversal in the current
  // shell is covered by game-destinations.spec.ts + home-visit.spec.ts.
  testIgnore: ['**/_diag-*.spec.ts', '**/_debug-*.spec.ts', '**/legacy-studio/**', '**/doors.spec.ts'],
  timeout: 90000,
  expect: {
    timeout: 15000,
  },
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    // CI images may ship Chrome but no Playwright browser download.
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    // Use the host GPU when available; SwiftShader makes the 3D world ~1 fps.
    // Chromium throttles timers/renderers on backgrounded windows, which
    // stalls a second account's sign-in while the first is in the world.
    launchOptions: {
      args: [
        '--enable-gpu',
        '--use-angle=gl',
        '--disable-background-timer-throttling',
        '--disable-backgrounding-occluded-windows',
        '--disable-renderer-backgrounding',
      ],
    },
  },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 120000,
    env: process.env,
  },
})
