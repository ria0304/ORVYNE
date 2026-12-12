import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests/e2e',
  // Temporary diagnostics live beside the suite but are not part of it.
  testIgnore: ['**/_diag-*.spec.ts', '**/_debug-*.spec.ts'],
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
    launchOptions: {
      args: ['--enable-gpu', '--use-angle=gl'],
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
