import { readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

interface GatewayState { pid: number; dir: string; log: string }

const PORT = Number(process.env.ORVYNE_E2E_GATEWAY_PORT || 8001)
const STATE_FILE = join(tmpdir(), `orvyne-e2e-gateway-${PORT}.json`)

async function waitForExit(pid: number, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try { process.kill(pid, 0) } catch { return true }
    await new Promise(r => setTimeout(r, 100))
  }
  return false
}

export default async function globalTeardown(): Promise<void> {
  if (process.env.ORVYNE_E2E_REUSE_GATEWAY === '1') return
  let state: GatewayState
  try {
    state = JSON.parse(readFileSync(STATE_FILE, 'utf8')) as GatewayState
  } catch {
    return
  }
  try { process.kill(state.pid, 'SIGTERM') } catch { /* already gone */ }
  if (!(await waitForExit(state.pid, 5000))) {
    try { process.kill(state.pid, 'SIGKILL') } catch { /* already gone */ }
    await waitForExit(state.pid, 2000)
  }
  try { rmSync(state.dir, { recursive: true, force: true }) } catch { /* best effort */ }
  try { rmSync(STATE_FILE, { force: true }) } catch { /* best effort */ }
}
