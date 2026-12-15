import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests/e2e',
  globalSetup: './tests/e2e/global-setup.ts',
  globalTeardown: './tests/e2e/global-teardown.ts',
  // Temporary diagnostics live beside the suite but are not part of it.
  // Legacy /studio specs are retired (route removed in the game-shell
  // redesign); see tests/e2e/legacy-studio/README.md.
  testIgnore: ['**/_diag-*.spec.ts', '**/_debug-*.spec.ts', '**/legacy-studio/**'],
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
