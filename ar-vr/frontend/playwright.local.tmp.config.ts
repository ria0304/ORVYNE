import { defineConfig } from '@playwright/test'

const GATEWAY_PORT = process.env.ORVYNE_E2E_GATEWAY_PORT || '8012'
const WEB_PORT = process.env.E2E_WEB_PORT || '5174'
process.env.E2E_GATEWAY ??= `http://127.0.0.1:${GATEWAY_PORT}`

export default defineConfig({
  testDir: '/home/user/Downloads/ORVYNE-main/ar-vr/frontend/tests/e2e',
  globalSetup: '/home/user/Downloads/ORVYNE-main/ar-vr/frontend/tests/e2e/global-setup.ts',
  globalTeardown: '/home/user/Downloads/ORVYNE-main/ar-vr/frontend/tests/e2e/global-teardown.ts',
  testIgnore: ['**/_diag-*.spec.ts', '**/_debug-*.spec.ts', '**/legacy-studio/**', '**/doors.spec.ts'],
  timeout: 180000,
  expect: { timeout: 15000 },
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: 'off',
    screenshot: 'only-on-failure',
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
    command: `VITE_API_URL=http://127.0.0.1:${GATEWAY_PORT} npm run dev -- --host 127.0.0.1 --port ${WEB_PORT}`,
    cwd: '/home/user/Downloads/ORVYNE-main/ar-vr/frontend',
    url: `http://127.0.0.1:${WEB_PORT}`,
    reuseExistingServer: true,
    timeout: 120000,
    env: { ...process.env, VITE_API_URL: `http://127.0.0.1:${GATEWAY_PORT}` },
  },
})
