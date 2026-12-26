import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, openSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Every E2E run gets its own gateway on a throwaway SQLite database, so a
 * developer's accumulated dev DB (duplicate usernames, stale sessions, WAL
 * writes) can never change what the browser tests see. Set
 * ORVYNE_E2E_REUSE_GATEWAY=1 to attach to an already-running gateway.
 *
 * Concurrent runs (e.g. two agent sessions in one repo) must never kill
 * each other's gateway: the state file is keyed by the Playwright main
 * process PID, a live gateway owned by a live parent is left alone (the
 * port check below then fails cleanly), and only orphaned gateways whose
 * parent process is provably dead are reaped.
 */
const PORT = Number(process.env.ORVYNE_E2E_GATEWAY_PORT || 8001)
const BATISSE_PORT = Number(process.env.ORVYNE_E2E_BATISSE_PORT || 9001)
const WYA_PORT = Number(process.env.ORVYNE_E2E_WYA_PORT || 9002)
const HOST = '127.0.0.1'
const STATE_PREFIX = `orvyne-e2e-gateway-${PORT}-`
const STATE_FILE = join(tmpdir(), `${STATE_PREFIX}${process.pid}.json`)

interface GatewayState { pid: number; batissePid?: number; wyaPid?: number; parentPid?: number; dir: string; log: string }

export function gatewayUrl(): string {
  return `http://${HOST}:${PORT}`
}

async function healthy(): Promise<boolean> {
  try {
    const res = await fetch(`${gatewayUrl()}/api/health`, { signal: AbortSignal.timeout(1500) })
    return res.ok
  } catch {
    return false
  }
}

function pidAlive(pid: number): boolean {
  try { process.kill(pid, 0); return true } catch { return false }
}

/** True when the pid's cmdline looks like our uvicorn gateway (guards pid reuse). */
function isOurGateway(pid: number): boolean {
  try {
    const cmdline = readFileSync(`/proc/${pid}/cmdline`, 'utf8')
    return cmdline.includes('uvicorn') && (cmdline.includes('app.main') || cmdline.includes('main:app'))
  } catch {
    return false
  }
}

function killExisting(state: GatewayState): void {
  for (const pid of [state.pid, state.batissePid ?? -1, state.wyaPid ?? -1]) {
    if (pid > 0 && isOurGateway(pid)) {
      try { process.kill(pid, 'SIGTERM') } catch { /* already gone */ }
    }
  }
  try { rmSync(state.dir, { recursive: true, force: true }) } catch { /* best effort */ }
}

async function batisseHealthy(): Promise<boolean> {
  try {
    const res = await fetch(`http://${HOST}:${BATISSE_PORT}/api/health`, { signal: AbortSignal.timeout(1500) })
    return res.ok
  } catch {
    return false
  }
}

/**
 * Spawn an isolated BATISSE alongside the gateway (floor-plan specs upload
 * through the gateway to it). If a healthy BATISSE already owns the port
 * (e.g. a developer's dev instance), reuse it read-only and never kill it:
 * we only ever terminate the PID recorded in our own state file.
 * Non-fatal: without BATISSE the gateway still runs and plan uploads fail
 * honestly — only plan-dependent specs are affected.
 */
async function spawnBatisse(dir: string, python: string): Promise<number> {
  if (await batisseHealthy()) return -1
  const logPath = join(dir, 'batisse.log')
  const logFd = openSync(logPath, 'a')
  const batisseBackend = resolve(fileURLToPath(new URL('.', import.meta.url)), '../../../../batisse/backend')
  const child: ChildProcess = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', HOST, '--port', String(BATISSE_PORT)],
    {
      cwd: batisseBackend,
      env: {
        ...process.env,
        PLAN2REALITY_DB: `sqlite:///${join(dir, 'batisse-e2e.db')}`,
      },
      stdio: ['ignore', logFd, logFd],
    },
  )
  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode != null) break
    if (await batisseHealthy()) {
      child.unref()
      return child.pid ?? -1
    }
    await new Promise(r => setTimeout(r, 250))
  }
  try { child.kill('SIGTERM') } catch { /* already gone */ }
  console.warn(`[e2e] BATISSE did not become healthy on :${BATISSE_PORT}; plan-upload specs will fail honestly. Log: ${logPath}`)
  return -1
}

async function wyaHealthy(): Promise<boolean> {
  try {
    const res = await fetch(`http://${HOST}:${WYA_PORT}/health`, { signal: AbortSignal.timeout(1500) })
    return res.ok
  } catch {
    return false
  }
}

/**
 * Spawn an isolated WYA alongside gateway+BATISSE (clothing purchases and
 * Luna live-mode link go through it). Reuses a healthy instance on the
 * port without ever killing it; non-fatal if it cannot start.
 */
async function spawnWya(dir: string, python: string): Promise<number> {
  if (await wyaHealthy()) return -1
  const logPath = join(dir, 'wya.log')
  const logFd = openSync(logPath, 'a')
  const wyaBackend = resolve(fileURLToPath(new URL('.', import.meta.url)), '../../../../WYA-Whats-Your-Aesthetic-main')
  const child: ChildProcess = spawn(
    python,
    ['-m', 'uvicorn', 'main:app', '--host', HOST, '--port', String(WYA_PORT)],
    {
      cwd: wyaBackend,
      env: {
        ...process.env,
        DB_PATH: join(dir, 'wya-e2e.db'),
        FAISS_DIR: join(dir, 'faiss'),
        // WYA refuses to mint tokens without JWT_SECRET, and its
        // per-route register/login rate limits (3/min) would break a
        // suite that links hundreds of fresh users — both documented
        // test-only switches, never used outside e2e.
        JWT_SECRET: process.env.JWT_SECRET || 'orvyne-e2e-secret',
        RATE_LIMIT_ENABLED: 'false',
      },
      stdio: ['ignore', logFd, logFd],
    },
  )
  const deadline = Date.now() + 90000
  while (Date.now() < deadline) {
    if (child.exitCode != null) break
    if (await wyaHealthy()) {
      child.unref()
      return child.pid ?? -1
    }
    await new Promise(r => setTimeout(r, 250))
  }
  try { child.kill('SIGTERM') } catch { /* already gone */ }
  console.warn(`[e2e] WYA did not become healthy on :${WYA_PORT}; WYA-dependent specs will fail honestly. Log: ${logPath}`)
  return -1
}

/**
 * Pay the cold-start cost once, before any spec runs: register a throwaway
 * account through the gateway (which links WYA/TryOn in the background), hit
 * the hydration endpoints the shell calls on entry, and wait until the WYA
 * link settles. Without this the first UI registration pays WYA's import and
 * link latency inside its own timeout, which is exactly how the
 * register-to-title step used to flake.
 *
 * Best effort: a cold or unavailable downstream must not fail the run.
 */
async function warmUpServices(): Promise<void> {
  const email = `e2e-warmup-${Date.now()}@example.test`
  const password = 'warmup-password-1'
  try {
    const registered = await fetch(`${gatewayUrl()}/api/auth/register`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ email, password, full_name: 'E2E Warm-up' }),
      signal: AbortSignal.timeout(30000),
    })
    if (!registered.ok) {
      console.warn(`[e2e] warm-up registration returned ${registered.status}; continuing cold`)
      return
    }
    const { access_token: token } = await registered.json() as { access_token?: string }
    if (!token) return
    const headers = { authorization: `Bearer ${token}` }
    // Hydration reads: identity + outfit + game state.
    await Promise.all([
      fetch(`${gatewayUrl()}/api/identity/appearance`, { headers, signal: AbortSignal.timeout(15000) }),
      fetch(`${gatewayUrl()}/api/identity/outfit`, { headers, signal: AbortSignal.timeout(15000) }),
      fetch(`${gatewayUrl()}/api/game/state`, { headers, signal: AbortSignal.timeout(15000) }),
    ]).catch(() => undefined)
    const deadline = Date.now() + 60000
    while (Date.now() < deadline) {
      const me = await fetch(`${gatewayUrl()}/api/auth/me`, { headers, signal: AbortSignal.timeout(10000) })
      if (!me.ok) break
      const data = await me.json() as { services?: Record<string, string> }
      const wya = data.services?.wya
      if (wya && wya !== 'linking') {
        console.log(`[e2e] warm-up complete (wya: ${wya})`)
        return
      }
      await new Promise(r => setTimeout(r, 500))
    }
    console.warn('[e2e] warm-up timed out waiting for WYA link; continuing')
  } catch (error) {
    console.warn(`[e2e] warm-up failed: ${error instanceof Error ? error.message : String(error)}`)
  }
}

async function waitForExit(pid: number, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try { process.kill(pid, 0) } catch { return }
    await new Promise(r => setTimeout(r, 100))
  }
}

/**
 * Reap gateways left behind by interrupted runs: state files whose owning
 * Playwright process is dead. A state file whose parent is still alive
 * belongs to a concurrent run and is never touched.
 */
async function reapOrphanedGateways(): Promise<void> {
  let entries: string[]
  try { entries = readdirSync(tmpdir()) } catch { return }
  for (const entry of entries) {
    if (!entry.startsWith(STATE_PREFIX) || !entry.endsWith('.json')) continue
    const file = join(tmpdir(), entry)
    try {
      const state = JSON.parse(readFileSync(file, 'utf8')) as GatewayState
      const parentPid = state.parentPid ?? Number(entry.slice(STATE_PREFIX.length, -'.json'.length))
      if (!parentPid || pidAlive(parentPid)) continue
      killExisting(state)
      await waitForExit(state.pid, 3000)
      try { rmSync(file, { force: true }) } catch { /* best effort */ }
    } catch { /* unreadable state: leave it */ }
  }
}

export default async function globalSetup(): Promise<void> {
  // Specs read E2E_GATEWAY for direct API calls; publish the isolated
  // gateway's URL so an alternate ORVYNE_E2E_GATEWAY_PORT just works.
  // (Browser traffic in dev follows VITE_API_URL; preview builds have
  // their API origin baked in at build time — keep those on :8001.)
  process.env.E2E_GATEWAY = gatewayUrl()
  if (process.env.ORVYNE_E2E_REUSE_GATEWAY === '1') {
    if (!(await healthy())) throw new Error(`ORVYNE_E2E_REUSE_GATEWAY=1 but no gateway answers at ${gatewayUrl()}`)
    await warmUpServices()
    return
  }

  await reapOrphanedGateways()

  if (await healthy()) {
    throw new Error(
      `A gateway is already listening at ${gatewayUrl()}. Stop it, or set ` +
      'ORVYNE_E2E_REUSE_GATEWAY=1 to run against it (not isolated).',
    )
  }

  const dir = mkdtempSync(join(tmpdir(), 'orvyne-e2e-'))
  const dbPath = join(dir, 'e2e.db')
  const logPath = join(dir, 'gateway.log')
  const logFd = openSync(logPath, 'a')
  const backend = resolve(fileURLToPath(new URL('.', import.meta.url)), '../../../backend')
  const python = process.env.PYTHON || process.env.PYTHON_BIN || 'python'
  const batissePid = await spawnBatisse(dir, python)
  const wyaPid = await spawnWya(dir, python)
  const child: ChildProcess = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', HOST, '--port', String(PORT)],
    {
      cwd: backend,
      env: {
        ...process.env,
        DATABASE_URL: `sqlite:///${dbPath}`,
        BATISSE_BASE_URL: process.env.BATISSE_BASE_URL || `http://${HOST}:${BATISSE_PORT}`,
        WYA_BASE_URL: process.env.WYA_BASE_URL || `http://${HOST}:${WYA_PORT}`,
        INTEGRATION_JWT_SECRET: process.env.INTEGRATION_JWT_SECRET || 'orvyne-e2e-secret',
        ORVYNE_E2E: '1',
        ORVYNE_ADMIN_EMAILS: process.env.ORVYNE_ADMIN_EMAILS || 'orvyne-e2e-admin@example.test',
        RATE_LIMIT_ENABLED: 'false',
      },
      stdio: ['ignore', logFd, logFd],
    },
  )

  const state: GatewayState = { pid: child.pid ?? -1, batissePid, wyaPid, parentPid: process.pid, dir, log: logPath }
  writeFileSync(STATE_FILE, JSON.stringify(state))

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode != null) {
      const tail = readFileSync(logPath, 'utf8').split('\n').slice(-20).join('\n')
      killExisting(state)
      try { rmSync(STATE_FILE, { force: true }) } catch { /* best effort */ }
      throw new Error(`E2E gateway exited early (code ${child.exitCode}). Log:\n${tail}`)
    }
    if (await healthy()) {
      child.unref()
      await warmUpServices()
      return
    }
    await new Promise(r => setTimeout(r, 250))
  }
  killExisting(state)
  try { rmSync(STATE_FILE, { force: true }) } catch { /* best effort */ }
  throw new Error(`E2E gateway did not become healthy at ${gatewayUrl()} within 60s.`)
}
