import { execFile, spawn, spawnSync, type ChildProcess } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import type { BackendStatus } from '../shared/ipc';

export interface BackendManagerOptions {
  repoRoot: string;
  healthUrl?: string;
  authToken?: string;
  pythonCandidates?: string[];
  probeTimeoutMs?: number;
  startupTimeoutMs?: number;
  pollIntervalMs?: number;
  gracefulStopTimeoutMs?: number;
  onStatusChange?: (status: BackendStatus) => void;
}

const DEFAULT_HEALTH_URL = 'http://127.0.0.1:18765/health';
const FALLBACK_PYTHON_PATH = 'E:\\Python3.14\\python.exe';

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function killProcessTreeWindows(pid: number, force: boolean): Promise<boolean> {
  return new Promise((resolve) => {
    const args = ['/PID', String(pid), '/T'];
    if (force) {
      args.push('/F');
    }
    execFile('taskkill', args, { windowsHide: true }, (error) => {
      resolve(!error);
    });
  });
}

function waitForExit(child: ChildProcess, timeoutMs: number): Promise<boolean> {
  if (child.exitCode !== null || child.signalCode !== null) {
    return Promise.resolve(true);
  }
  return new Promise((resolve) => {
    let settled = false;
    const onExit = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve(true);
    };
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      child.off('exit', onExit);
      resolve(false);
    }, timeoutMs);
    child.once('exit', onExit);
  });
}

/**
 * Manages the local Python WebSocket backend lifecycle for Electron:
 * 1. Probes /health first; reuses any already-running external backend (never kills it on exit).
 * 2. Otherwise spawns `services/core` with `windowsHide: true` and `PYTHONUTF8=1`.
 * 3. Terminates the entire managed process tree cleanly on Electron quit (critical for Windows
 *    venv redirector stubs so no orphan Python process remains holding port 18765).
 */
export class PythonBackendManager {
  private readonly coreCwd: string;
  private readonly healthUrl: string;
  private readonly authToken: string;
  private readonly pythonCandidates: string[];
  private readonly probeTimeoutMs: number;
  private readonly startupTimeoutMs: number;
  private readonly pollIntervalMs: number;
  private readonly gracefulStopTimeoutMs: number;
  private readonly onStatusChange?: (status: BackendStatus) => void;

  private status: BackendStatus = 'disconnected';
  private managedChild: ChildProcess | null = null;
  private managedPid: number | null = null;
  private lastError: string | null = null;
  private shuttingDown = false;
  private startPromise: Promise<BackendStatus> | null = null;
  private stopPromise: Promise<void> | null = null;
  private recentOutput: string[] = [];

  constructor(options: BackendManagerOptions) {
    this.coreCwd = path.resolve(options.repoRoot, 'services/core');
    this.healthUrl = options.healthUrl ?? DEFAULT_HEALTH_URL;
    this.authToken =
      (options.authToken ?? process.env.KURISU_GATEWAY_TOKEN ?? '').trim() ||
      crypto.randomBytes(24).toString('hex');
    this.pythonCandidates = options.pythonCandidates ?? [
      path.resolve(options.repoRoot, 'runtime/python/python.exe'),
      path.resolve(options.repoRoot, 'services/core/.venv/Scripts/python.exe'),
      FALLBACK_PYTHON_PATH
    ];
    this.probeTimeoutMs = options.probeTimeoutMs ?? 1000;
    this.startupTimeoutMs = options.startupTimeoutMs ?? 15_000;
    this.pollIntervalMs = options.pollIntervalMs ?? 200;
    this.gracefulStopTimeoutMs = options.gracefulStopTimeoutMs ?? 2000;
    this.onStatusChange = options.onStatusChange;
  }

  getStatus(): BackendStatus {
    return this.status;
  }

  getAuthToken(): string {
    return this.authToken;
  }

  getManagedPid(): number | null {
    return this.managedPid;
  }

  getLastError(): string | null {
    return this.lastError;
  }

  hasManagedProcess(): boolean {
    return (
      this.managedChild !== null &&
      this.managedChild.exitCode === null &&
      this.managedChild.signalCode === null &&
      this.managedPid !== null
    );
  }

  private setStatus(next: BackendStatus): void {
    if (this.status === next) return;
    this.status = next;
    this.onStatusChange?.(next);
  }

  private resolvePythonExecutable(): string | null {
    for (const candidate of this.pythonCandidates) {
      if (fs.existsSync(candidate)) {
        return candidate;
      }
    }
    return null;
  }

  async probeHealth(): Promise<boolean> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.probeTimeoutMs);
    try {
      const response = await fetch(this.healthUrl, {
        method: 'GET',
        signal: controller.signal
      });
      if (!response.ok) return false;
      const body = (await response.json()) as { status?: unknown };
      return body?.status === 'ok';
    } catch {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  ensureStarted(): Promise<BackendStatus> {
    if (this.shuttingDown) {
      return Promise.resolve(this.status);
    }
    if (this.startPromise) {
      return this.startPromise;
    }
    this.startPromise = this.doEnsureStarted().finally(() => {
      this.startPromise = null;
    });
    return this.startPromise;
  }

  private async doEnsureStarted(): Promise<BackendStatus> {
    this.lastError = null;

    if (this.hasManagedProcess()) {
      const alive = await this.probeHealth();
      if (alive) {
        this.setStatus('managed');
        return 'managed';
      }
    }

    // 1. Check if an external backend is already running on 127.0.0.1:18765
    this.setStatus('starting');
    if (await this.probeHealth()) {
      this.managedChild = null;
      this.managedPid = null;
      this.setStatus('external');
      console.log(`[Backend] Reusing external backend at ${this.healthUrl}`);
      return 'external';
    }

    // 2. Locate Python executable (.venv preferred, fallback E:\Python3.14\python.exe)
    const pythonPath = this.resolvePythonExecutable();
    if (!pythonPath) {
      this.lastError = `Python executable not found in candidates: ${this.pythonCandidates.join(', ')}`;
      console.error(`[Backend] ${this.lastError}`);
      this.setStatus('disconnected');
      return 'disconnected';
    }

    if (!fs.existsSync(this.coreCwd)) {
      this.lastError = `Backend working directory not found: ${this.coreCwd}`;
      console.error(`[Backend] ${this.lastError}`);
      this.setStatus('disconnected');
      return 'disconnected';
    }

    // 3. Spawn local gateway cleanly with zero console window on Windows
    this.recentOutput = [];
    const child = spawn(pythonPath, ['-m', 'app.main'], {
      cwd: this.coreCwd,
      env: {
        ...process.env,
        PYTHONUTF8: '1',
        PYTHONIOENCODING: 'utf-8',
        KURISU_GATEWAY_TOKEN: this.authToken,
        ...(process.env.VITE_DEV_SERVER_URL ? { KURISU_ALLOW_DEV_ORIGIN: '1' } : {})
      },
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe']
    });

    this.managedChild = child;
    this.managedPid = child.pid ?? null;

    const recordOutput = (chunk: Buffer | string, isErr: boolean) => {
      const text = chunk.toString().trim();
      if (!text) return;
      for (const line of text.split(/\r?\n/)) {
        if (!line) continue;
        this.recentOutput.push(line);
        if (this.recentOutput.length > 20) {
          this.recentOutput.shift();
        }
        if (isErr) {
          console.error(`[Backend] ${line}`);
        } else {
          console.log(`[Backend] ${line}`);
        }
      }
    };

    child.stdout?.on('data', (chunk: Buffer) => recordOutput(chunk, false));
    child.stderr?.on('data', (chunk: Buffer) => recordOutput(chunk, true));

    let exitedEarly = false;
    child.once('error', (err) => {
      exitedEarly = true;
      this.lastError = err.message;
      console.error(`[Backend] Failed to spawn Python backend: ${err.message}`);
      if (this.managedChild === child) {
        this.managedChild = null;
        this.managedPid = null;
      }
      if (!this.shuttingDown) {
        this.setStatus('disconnected');
      }
    });

    child.once('exit', (code, signal) => {
      exitedEarly = true;
      if (this.managedChild === child) {
        this.managedChild = null;
        this.managedPid = null;
      }
      if (!this.shuttingDown) {
        console.warn(`[Backend] Managed process exited unexpectedly (code=${code}, signal=${signal})`);
        this.setStatus('disconnected');
      }
    });

    // 4. Poll /health until ready, early exit, or timeout
    const deadline = Date.now() + this.startupTimeoutMs;
    while (Date.now() < deadline && !exitedEarly && !this.shuttingDown) {
      if (await this.probeHealth()) {
        console.log(`[Backend] Managed backend ready (pid=${this.managedPid}, python=${pythonPath})`);
        this.setStatus('managed');
        return 'managed';
      }
      await delay(this.pollIntervalMs);
    }

    if (this.shuttingDown) {
      return this.status;
    }

    const tail = this.recentOutput.slice(-5).join(' | ');
    this.lastError = exitedEarly
      ? `Backend exited before becoming healthy.${tail ? ` Output: ${tail}` : ''}`
      : `Backend health check timed out after ${this.startupTimeoutMs}ms.${tail ? ` Output: ${tail}` : ''}`;
    console.error(`[Backend] ${this.lastError}`);

    await this.terminateManagedChild();
    this.setStatus('disconnected');
    return 'disconnected';
  }

  async stop(): Promise<void> {
    this.shuttingDown = true;
    if (this.stopPromise) {
      return this.stopPromise;
    }
    this.stopPromise = this.terminateManagedChild().finally(() => {
      this.stopPromise = null;
    });
    return this.stopPromise;
  }

  private async terminateManagedChild(): Promise<void> {
    const child = this.managedChild;
    const pid = this.managedPid;

    // Critical safety rule: never touch external/unmanaged backend processes.
    if (!child || pid === null) {
      return;
    }

    console.log(`[Backend] Stopping managed backend process tree (pid=${pid})...`);
    try {
      if (process.platform === 'win32') {
        // Windows venv python.exe is a redirector stub spawning the real interpreter as a child.
        // Terminate the entire process tree (/T) so port 18765 is cleanly released.
        const softSent = await killProcessTreeWindows(pid, false);
        const exitedGracefully = softSent
          ? await waitForExit(child, this.gracefulStopTimeoutMs)
          : false;
        if (!exitedGracefully && child.exitCode === null && child.signalCode === null) {
          await killProcessTreeWindows(pid, true);
          await waitForExit(child, 2000);
        }
      } else {
        child.kill('SIGTERM');
        const exitedGracefully = await waitForExit(child, this.gracefulStopTimeoutMs);
        if (!exitedGracefully && child.exitCode === null && child.signalCode === null) {
          child.kill('SIGKILL');
          await waitForExit(child, 2000);
        }
      }
    } catch (err) {
      console.error(`[Backend] Error while stopping managed backend pid=${pid}:`, err);
    } finally {
      this.managedChild = null;
      this.managedPid = null;
      this.setStatus('disconnected');
    }
  }

  /**
   * Synchronous last-resort cleanup for abrupt exit paths (e.g. `will-quit` if async quit skipped).
   * Strictly only runs when a managed process is still alive.
   */
  stopSyncFallback(): void {
    const child = this.managedChild;
    const pid = this.managedPid;
    if (!child || pid === null || child.exitCode !== null || child.signalCode !== null) {
      return;
    }
    this.shuttingDown = true;
    try {
      if (process.platform === 'win32') {
        spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], {
          windowsHide: true,
          stdio: 'ignore'
        });
      } else {
        child.kill('SIGKILL');
      }
    } catch {
      // ignore during forced shutdown
    } finally {
      this.managedChild = null;
      this.managedPid = null;
    }
  }
}
