import { readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

interface GatewayState { pid: number; batissePid?: number; wyaPid?: number; parentPid?: number; dir: string; log: string }

const PORT = Number(process.env.ORVYNE_E2E_GATEWAY_PORT || 8001)
const STATE_PREFIX = `orvyne-e2e-gateway-${PORT}-`
const STATE_FILE = join(tmpdir(), `${STATE_PREFIX}${process.pid}.json`)

/** True when the pid's cmdline looks like our uvicorn gateway (guards pid reuse). */
function isOurGateway(pid: number): boolean {
  try {
    const cmdline = readFileSync(`/proc/${pid}/cmdline`, 'utf8')
    return cmdline.includes('uvicorn') && (cmdline.includes('app.main') || cmdline.includes('main:app'))
  } catch {
    return false
  }
}

async function waitForExit(pid: number, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try { process.kill(pid, 0) } catch { return true }
    await new Promise(r => setTimeout(r, 100))
  }
  return false
}

function loadState(file: string): GatewayState | null {
  try { return JSON.parse(readFileSync(file, 'utf8')) as GatewayState } catch { return null }
}

export default async function globalTeardown(): Promise<void> {
  if (process.env.ORVYNE_E2E_REUSE_GATEWAY === '1') return
  // Prefer this process's own state file; fall back to any state file this
  // process recorded (covers a differing setup/teardown pid) or whose
  // recorded parent is provably dead — but never touch a concurrent run's
  // gateway, whose parentPid is a live other pid.
  let state = loadState(STATE_FILE)
  if (!state) {
    try {
      for (const entry of readdirSync(tmpdir())) {
        if (!entry.startsWith(STATE_PREFIX) || !entry.endsWith('.json')) continue
        const candidate = loadState(join(tmpdir(), entry))
        if (!candidate) continue
        let parentAlive = true
        try { if (candidate.parentPid) process.kill(candidate.parentPid, 0) } catch { parentAlive = false }
        if (candidate.parentPid === process.pid || !parentAlive) { state = candidate; break }
      }
    } catch { /* no state files */ }
  }
  if (!state) return
  for (const pid of [state.pid, state.batissePid ?? -1, state.wyaPid ?? -1]) {
    if (pid > 0 && isOurGateway(pid)) {
      try { process.kill(pid, 'SIGTERM') } catch { /* already gone */ }
      if (!(await waitForExit(pid, 5000))) {
        try { process.kill(pid, 'SIGKILL') } catch { /* already gone */ }
        await waitForExit(pid, 2000)
      }
    }
  }
  try { rmSync(state.dir, { recursive: true, force: true }) } catch { /* best effort */ }
  try { rmSync(STATE_FILE, { force: true }) } catch { /* best effort */ }
}
