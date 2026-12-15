import { defineConfig } from '@playwright/test'

// Specs call the gateway directly via E2E_GATEWAY (default :8001 in each
// spec). Publish the isolated gateway's URL (see playwright.config.ts).
// Note: browser traffic still follows the API origin baked into the
// preview build, so preview runs should keep the gateway on that port.
process.env.E2E_GATEWAY ??= `http://127.0.0.1:${process.env.ORVYNE_E2E_GATEWAY_PORT || 8001}`

/**
 * Production-build e2e (R2 A1/A4): same specs as playwright.config.ts but
 * served by `vite preview` — no dev-server HMR, so concurrent file saves
 * cannot reload the page mid-test (the R1 flake source).
 *
 * Prereqs: a gateway must be listening on the API origin baked into the
 * build. Build+serve manually, e.g.:
 *   VITE_API_URL=http://127.0.0.1:8002 npm run build
 *   npx vite preview --host 127.0.0.1 --port 4173
 * Rebuild + restart the preview server after code changes (an already
 * running server on 4173 is reused).
 */
export default defineConfig({
  testDir: './tests/e2e',
  globalSetup: './tests/e2e/global-setup.ts',
  globalTeardown: './tests/e2e/global-teardown.ts',
  // Legacy /studio specs retired (route removed); see tests/e2e/legacy-studio/README.md.
  testIgnore: ['**/_diag-*.spec.ts', '**/_debug-*.spec.ts', '**/legacy-studio/**'],
  timeout: 90000,
  expect: {
    timeout: 15000,
  },
  use: {
    baseURL: 'http://127.0.0.1:4173',
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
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
    command: 'npx vite preview --host 127.0.0.1 --port 4173',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: true,
    timeout: 120000,
    env: process.env,
  },
})
