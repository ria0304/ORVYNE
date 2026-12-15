import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtempSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Every E2E run gets its own gateway on a throwaway SQLite database, so a
 * developer's accumulated dev DB (duplicate usernames, stale sessions, WAL
 * writes) can never change what the browser tests see. Set
 * ORVYNE_E2E_REUSE_GATEWAY=1 to attach to an already-running gateway.
 */
const PORT = Number(process.env.ORVYNE_E2E_GATEWAY_PORT || 8001)
const HOST = '127.0.0.1'
const STATE_FILE = join(tmpdir(), `orvyne-e2e-gateway-${PORT}.json`)

interface GatewayState { pid: number; dir: string; log: string }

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

function killExisting(state: GatewayState): void {
  try { process.kill(state.pid, 'SIGTERM') } catch { /* already gone */ }
  try { rmSync(state.dir, { recursive: true, force: true }) } catch { /* best effort */ }
  try { rmSync(STATE_FILE, { force: true }) } catch { /* best effort */ }
}

async function waitForExit(pid: number, timeoutMs: number): Promise<void> {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try { process.kill(pid, 0) } catch { return }
    await new Promise(r => setTimeout(r, 100))
  }
}

export default async function globalSetup(): Promise<void> {
  if (process.env.ORVYNE_E2E_REUSE_GATEWAY === '1') {
    if (!(await healthy())) throw new Error(`ORVYNE_E2E_REUSE_GATEWAY=1 but no gateway answers at ${gatewayUrl()}`)
    return
  }

  // A previous interrupted run may have left its gateway behind.
  try {
    const previous = JSON.parse(readFileSync(STATE_FILE, 'utf8')) as GatewayState
    killExisting(previous)
    await waitForExit(previous.pid, 3000)
  } catch { /* no previous state */ }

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
  const child: ChildProcess = spawn(
    python,
    ['-m', 'uvicorn', 'app.main:app', '--host', HOST, '--port', String(PORT)],
    {
      cwd: backend,
      env: {
        ...process.env,
        DATABASE_URL: `sqlite:///${dbPath}`,
        INTEGRATION_JWT_SECRET: process.env.INTEGRATION_JWT_SECRET || 'orvyne-e2e-secret',
        ORVYNE_E2E: '1',
      },
      stdio: ['ignore', logFd, logFd],
    },
  )

  const state: GatewayState = { pid: child.pid ?? -1, dir, log: logPath }
  writeFileSync(STATE_FILE, JSON.stringify(state))

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode != null) {
      const tail = readFileSync(logPath, 'utf8').split('\n').slice(-20).join('\n')
      killExisting(state)
      throw new Error(`E2E gateway exited early (code ${child.exitCode}). Log:\n${tail}`)
    }
    if (await healthy()) {
      child.unref()
      return
    }
    await new Promise(r => setTimeout(r, 250))
  }
  killExisting(state)
  throw new Error(`E2E gateway did not become healthy at ${gatewayUrl()} within 60s.`)
}
